"""The Settings page as data (W3.3 P1; the RUNBOOK's *The catalog*): its sections, its rows in order, when each shows,
what each control reads, and what a change writes. Qt-free and Tk-free: the page (`settings_page.py`) paints what this
says and hands every change on through `change()`; it decides nothing.

- **Sections** in the mock's order, with Language & Parsing after Level (05 §5.7). A section with no visible row is left
  out of the page and the nav.
- **Rows** (`Row`): `keys` the settings a control writes (a top-level key, or a dotted `logic.` path); `reaches` the
  ones a door row's window holds (decks, fields, the deck pickers, Speech's tunables, Backfill's note types — reached
  there, shown here, never written here: 🧭 call 3; a `PROGRAM_ROWS` row's program, its own picker's); `adv` under
  *More options*; `group` a group name above it; `sub` indented under the row above; `when(settings, language, ctx)`
  whether it shows; `door` the opener names (`app/qt/windows.OPENERS`) its buttons open; `target` unused (the
  summary it pointed went with S3's route).
- **Kinds:** `toggle` (a bool key; with `options` one value of a list key, Q31) · `choice` (one of a few) · `cards`
  (choice cards, a line under each) · `tablets` (a list value's picks, each lit one ticked — never the vein a choice
  draws under its one, so no multi-pick reads as a pick-one: Q31; picks a word each says better are switches, a row
  each) · `list` (a list value: its items + the empty bed) · `slider` (the level) · `number` · `range` (two numbers) ·
  `text` · `select` (a long one-of) · `door` · `status` · `link` · `links` (a block of its
  own: its title, then a button per page in `options` across its width, a9.1) · `action` (an export, P11) ·
  `custom` (a row its own package draws: Connect's switch, the store lines, the placing rules, Anki Miner's card, the
  credits…).
- `ctx`: a frozenset of the optional modules found (`installed_modules()`: "modules.junban", …), "koe_revealed" (the
  Speech reveal gate: `enable_koe` is in settings.json, `koe.is_revealed()`) and the known-words road chosen on the page
  ("road:anki" / "road:import"; page state, never a key — RUNBOOK 🧭 4). Row 13 (laptop fixes): "hato_found" (hato's
  entry in the shared tools folder), "miner_found" (`anki_miner.find`) and "looked" (the look has answered), each found
  on a worker — a row for a tool not here hides; its saved value is never touched.
- **Saving** (the RUNBOOK's rule, CLAUDE.md §6): `change()` returns only the row's own keys, and nothing for a value
  already there. A per-language value (`connect_backlog_cap`, `connect_video_folders`) comes back whole with only this
  language's entry changed, plus `update(file_dict)` that re-applies this one entry onto the file's value at write time
  (the intent keeper's S1; the settings service's `set(changes, update=update)`).

`NOT_SHOWN` names every setting no row shows, with why; `reachable()` every key a row shows. The test holds them to
`PLACED`: every setting in exactly one place.
"""
import copy
import importlib.util
import os
import re
import unicodedata
from collections import namedtuple
from collections.abc import Mapping

from app import plan_rules, settings_manager
from app.connect import settings_values
from app.connect import known_signal, review_loop
from app.qt import settings_ch_cards_strings as CARD_S
from app.qt import settings_ch_flags_strings as FLAG_S
from app.qt import settings_strings as S
from app.qt import settings_ch_shelf_strings as SHELF
from app.qt import settings_words_strings as WORDS_S
from app.services import journey_settings as J
from app.services import tools_found

# S5: the *Your words* chapters' own strings laid over the shared table (BUILD-PLAN § 5.2 #19)
S.ROWS.update(WORDS_S.ROWS)
# S8: a chapter's own strings table laid over the shared one (BUILD-PLAN § 5.2 #19): Card look's rows' words; S10:
# Ahead's and Flags'
for _table, _own in ((S.ROWS, CARD_S.ROWS), (S.OPTIONS, CARD_S.OPTIONS), (S.OPTION_LINES, CARD_S.OPTION_LINES),
                     (S.OPTION_TIPS, CARD_S.OPTION_TIPS), (S.ROWS, FLAG_S.ROWS)):
    _table.update(_own)

Section = namedtuple("Section", "id icon name")
Row = namedtuple("Row",
                 "id section kind keys label help tip words options adv group sub when door reaches target bounds")

MODULES = ("modules.junban", "modules.koe", "modules.youtube_downloader", "modules.irodori")
LANGUAGES = ("ja", "zh")
PER_LANGUAGE = ("connect_backlog_cap", "connect_video_folders", "strategy_by_language", "sentence_target_by_language")
# WL-4 (WHITELIST Q7): *Choose words by* and Coverage %'s target, each language's own — {language: value}, a language
# not named reading the top-level key (`settings_manager.picks` / `sentence_target`; an older build reads only `strategy`);
# Coverage %'s target counts sentences since COVERAGE-SENT (3.0.27): the word target's keys are retired (NOT_SHOWN)
BY_LANGUAGE = {"strategy_by_language": "strategy", "sentence_target_by_language": "sentence_target"}
CHOSEN = "known_from_anki_chosen"                    # Kantan-B3: written beside its pick (`change`)
SWAP_CHOSEN = "swap_in_place_chosen"                 # FS-2: written beside *Swap gives*' pick (`change`)
UKAI_SYNCED = settings_manager.UKAI_SYNCED           # UKAI-SYNC-2WAY: `<key>_at` beside a pick (`change`)

# S2 (the Settings revamp, BUILD-PLAN § 2; DESIGN-LANGUAGE): four acts over 13 chapters, in r7's order — each chapter a
# question, its picture, a few rows and the fold. App sits in the shelf's act, as r7's list. S3 (the frame): the setup
# route on top takes ★ Your setup's place (its five summaries retired), and Tools is last, in no act: its own screen
# behind the *Settings · Tools* switch
ACTS = (
    ("words", ("know", "level", "words")),
    ("sentences", ("focus", "line", "length", "spoil")),
    ("cards", ("card", "ahead", "flags")),
    ("shelf", ("library", "journey", "app")),
)
CHAPTERS = tuple(chapter for _act, chapters in ACTS for chapter in chapters)
ROUTE = ("know", "level", "focus", "length", "spoil", "card", "ahead", "library")    # the setup route's eight, in order
HEADS = ACTS
HEAD_OF = {section: head for head, sections in HEADS for section in sections}
_ICONS = {"know": "words", "level": "level", "words": "text", "focus": "sentence", "line": "sentence",
          "length": "sentence", "spoil": "reading", "card": "fill", "ahead": "anki", "flags": "order",
          "library": "content", "journey": "reading", "app": "app", "tools": "link"}
SECTIONS = tuple(Section(id_, _ICONS[id_], S.SECTIONS[id_]) for id_ in CHAPTERS + ("tools",))
# Every section id before S2 -> the chapter that holds its rows now (`locate`: an old `open_setting` / `settings:`
# target still lands; the targets test walks every caller). A section split over chapters goes where most of its rows went
SECTION_MOVED = {"known": "know", "anki": "ahead", "junban": "tools", "backfill": "card", "parsing": "words",
                 "content": "library", "arrivals": "library", "connect": "tools", "reading": "journey",
                 "sentences": "focus", "export": "app", "setup": "know"}
# S3: ★ Your setup's five summaries (retired: the route says it) -> the setting each one's *Change ›* went to
ROW_MOVED = {"setup_known": "know", "setup_anki": "ahead", "setup_mining": "ahead", "setup_level": "level",
             "setup_cards": "enable_junban",
             # S11: *Check for updates* + *Update automatically* -> one choice, *Updates*
             "update_check_enabled": "updates", "auto_update_enabled": "updates",
             # S8: Backfill's four fills and 順's marks are one row of chips now (*Surasura adds*)
             "backfill_patterns": "card_adds", "backfill_sentence": "card_adds", "backfill_furigana": "card_adds",
             "backfill_pitch": "card_adds", "junban_tag_markers": "card_adds",
             "set_up_again": "know",       # S4: *Set up again* retired — *Walk it again* on the route, over Known words
             # FRICTION-SETTINGS: rows not shown — a link to one lands where it sat (a shipped What's new names the pace)
             "connect_card_pace": "ahead", "anki_connect_url": "ahead", "anki_sync_delay_min": "ahead",
             "automation": "ahead", "logic.automation": "ahead", "junban_own_tag": "junban_order_all",
             "connect_anki_miner_profile": "anki_miner"}
# The old sections whose name and tag still find their rows (S1: 順 Junban / Backfill; `find`): row id -> that section
WAS_IN = {**{id_: "junban" for id_ in (
              "enable_junban", "junban_scope", "junban_phrases", "junban_off_list", "junban_later_flag",
              "junban_later_suspend", "junban_auto_reorder", "junban_auto_actions", "put_back",
              "junban_write_frequency", "junban_frequency_field", "junban_write_freqsort", "junban_tag",
              "junban_only_markers")},
          **{id_: "backfill" for id_ in (
              "card_adds", "junban_sentence_pitch", "junban_backfill_cards", "junban_backfill_replace",
              "junban_auto_backfill")}}

# Doors no `OPENERS` entry held when this was written, and who brings each (the intent keeper's S8: none pending at
# release — `pending(registered)` lists the ones still missing; an entry that has landed is harmless until tidied).
PENDING_OPENERS = {
    "apkg_known": "W3.4 row 2", "migaku": "W3.4 row 2", "jiten": "W3.4 row 2",
    "anki": "W3.4 row 3", "koe": "W3.4 row 4",
    "backfill": "W3.4 row 5", "junban": "W3.4 row 6", "put-back": "W3.4 row 6",
}

# Who fills each empty slot the page leaves (a summary, status, custom or action row: `SettingsPage.custom_row`): the
# module that draws it, or "pending: <who>" for a row still to come (the intent keeper's B2: a slot nobody fills is a
# row with nothing to click — the test fails on one missing here). PL's logos sit beside the words, never in a slot.
_LIVE, _CONNECT_ROWS, _RULES = "app.qt.settings_live", "app.qt.settings_connect", "app.qt.settings_rules"
_STORE = "app.qt.settings_store"
_SHELF = "app.qt.settings_ch_shelf"
_WORDS = "app.qt.settings_ch_words"
_SENTENCES = "app.qt.settings_ch_sentences"     # (S7's pictures are their rows' own controls: the rows stay hidden)
FILLED_BY = {
    "anki_connection": _LIVE, "hato": _LIVE, "ukai": _LIVE, "jimaku": _LIVE, "anilist": _LIVE, "more_from_houseki": _LIVE,
    "ukai_setup": _LIVE,                        # UKAI-SETUP: Ukai inside Surasura, its buttons + steps
    "piyo_phone_link": _LIVE,                   # Piyo on the phone: *Link a phone*
    "connect_needs_miner": _LIVE,               # row 13
    "anki_profile": _LIVE,                      # ANKI-PROFILE
    "export_frequency_list": _LIVE, "export_reading_words": _LIVE, "export_sentence_list": _LIVE,
    "logs": _LIVE, "data_credits": _LIVE, "version": _LIVE,
    "new_cards_a_day": _CONNECT_ROWS, "connect_enabled": _CONNECT_ROWS, "anki_miner": _CONNECT_ROWS,
    "placing_rules": _RULES,
    "library_folders": "app.qt.settings_sources",          # --- SRC W1b: the folders read where they are
    "fresh_library": "app.qt.settings_sources",            # --- K7: *Sort again or start over…*
    "mine_line": _STORE, "soon_line": _STORE,
    "settings_file": "app.qt.settings_io",                 # --- a6: *Export settings…* · *Import settings…*
    "keep_watched": _STORE,                     # --- W-1: the library's *Keep studying watched episodes*
    "new_cards_from": _STORE,                   # --- Kyou-A: the library's *Learn two shows at once* (Mado-PZ2)
    "remove_downloaded_covers": _LIVE,          # --- W3.2 L3
    "connect_tidy": _LIVE,                      # --- Kyou-SH2: *Tidy now*
    "connect_remake": _LIVE,                    # --- REMAKE: *Make my new cards again…*
    "practice_ai": _LIVE,                       # --- A6: the practice server's setup, one Copy per AI app
    "ai_audio": "modules.irodori.qt_settings",  # --- Iro-AA: the AI voice's beta (its switch, Install, Remove)
    "card_sound_add": _LIVE,                    # --- AUDIO-FILL: *Add sound* (+ its count)
    "card_sound_remove_ai": _LIVE,              # --- AUDIO-FILL: *Remove all AI audio…*
    "word_list": "app.qt.settings_word_list",   # --- WL-4: *Your word list* (its name, Change / Remove, its numbers)
    # S2: each chapter's picture, drawn by its chapter file (BUILD-PLAN § 2, § 6)
    "know_picture": _WORDS, "level_picture": _WORDS, "words_picture": _WORDS,      # S5 (level's: hidden, its control)
    "focus_picture": _SENTENCES, "line_picture": _SENTENCES, "length_picture": _SENTENCES,
    "spoil_picture": _SENTENCES, "card_picture": "app.qt.settings_ch_cards", "ahead_picture": "app.qt.settings_ch_flags",
    "flags_picture": "pending: none — r7 draws no picture here, so it stays hidden (S10, L3)",
    "library_picture": _SHELF, "journey_picture": _SHELF, "app_picture": _SHELF,      # S11 (L4): Your shelf
    "new_episode": _SHELF,                      # S11: *A new episode*, over the placing rules' two defaults
}


# --- when a row shows ---------------------------------------------------------------------------------------------- #
def _get(settings, key, default=None):
    """`key` (top-level, or a dotted `logic.` path) in `settings`, or `default` when it isn't there."""
    node = settings
    for part in key.split(".") if key.startswith("logic.") else [key]:
        if not isinstance(node, Mapping) or part not in node:
            return default
        node = node[part]
    return node


def _on(key):
    return lambda settings, language, ctx: bool(value_of(settings, key))


def _module(name):
    return lambda settings, language, ctx: name in ctx


def _all(*tests):
    return lambda settings, language, ctx: all(test(settings, language, ctx) for test in tests)


def _ja(settings, language, ctx):
    return language == "ja"


def _zh(settings, language, ctx):
    return language == "zh"


def _never(settings, language, ctx):
    return False


def known_road(settings, language, ctx=frozenset()):
    """The known-words road shown: the one the page chose ("road:anki" / "road:import" in `ctx`), else Anki when this
    language has decks chosen in `anki_sync_decks`, else Import (RUNBOOK 🧭 4: page state, never a key)."""
    if "road:import" in ctx:
        return "import"
    if "road:anki" in ctx:
        return "anki"
    return "anki" if _decks(settings, language) else "import"


def _road(road):
    return lambda settings, language, ctx: known_road(settings, language, ctx) == road


def _checking_updates(settings, language, ctx):
    """*Updates* is not Off: 🧪 *Test versions* means something only while the check runs."""
    return settings_manager.update_check_on(settings)


def _capped(settings, language, ctx):
    """*Keep up to* sets a limit in this language (0: none, where Tidy never acts: `tidy.over`)."""
    return settings_values.cap_of(plain(value_of(settings, "connect_backlog_cap")), language) > 0


RANK_FIELD = "Frequency"      # C13: the card layout's own rank field (Junban's default, `LAYOUT_FIELDS`)


def _own_rank_field(settings):
    """C13: the rank goes into a field the learner named — another than the layout's own (blank reads the layout's)."""
    held = value_of(settings, "junban_frequency_field")
    return isinstance(held, str) and held.strip() not in ("", RANK_FIELD)


def _anki_set_up(settings, language, ctx):
    """2.4's rule (`main.anki_sync_is_set_up`): decks chosen for any language."""
    decks = _get(settings, "anki_sync_decks")
    return isinstance(decks, Mapping) and any(bool(chosen) for chosen in decks.values())


def chosen(settings, language, ctx=None):
    """*Choose words by* for `language` as the page shows it (WL-4): "freq" · "coverage" · "list" — the language's own
    value, else the top-level one (`settings_manager.picks`' rule; a value no choice names reads the level). "list" only
    while the page's look found this language's list (`ctx` holds "list:<language>"): a list chosen whose file is gone
    reads the level, as a run reads it. Before the look answers (no "looked"), as saved: the page reads no disk."""
    value = _one(settings, "strategy_by_language", language)
    if value == "list" and ctx is not None and "looked" in ctx and f"list:{language}" not in ctx:
        return "freq"
    return value


def _coverage(settings, language, ctx):
    return chosen(settings, language, ctx) == "coverage"


def _list(settings, language, ctx):
    # as saved, never the look's: a list chosen whose file is gone keeps its row, which says so (*Choose a list…*)
    return chosen(settings, language) == "list"


# WL-4 (WHITELIST § 3.3, his 2): the rows a choice overrides go quiet — greyed in place, values kept, never written,
# their line *Off while … picks your words*: row id -> the choices that silence it
QUIET = {"level": ("coverage", "list"),             # the band picks nothing
         "auto_max_words": ("coverage", "list"),    # Automatic's floor
         "min_count": ("list",),                    # Coverage keeps it as its floor; the list mines a word said once
         "connect_every_word": ("list",),           # the list beats it
         "connect_sentence_dial": ("spoilers",),    # SPOILER-SAFE (Q7): *Spoilers: None* has no episode's own line
         "youtube_hear_auto": ("speech", "speech_large")}   # YT3-ROW: no speech model YT3's gate hears with
# YT3-ROW (Sonic 12-17): a quiet mode -> the page's ctx token that silences it (`Live._read_speech`:
# `hearing.model_missing` on a worker as Settings shows), and the modes whose line stands behind the row's ?, never in
# sight (no subtitle line: the row dims, its ? says what it needs)
SPEECH = {"speech": "speech:none", "speech_large": "speech:small"}
QUIET_ASIDE = frozenset(SPEECH)


def quiet(row, settings, language, ctx=None):
    """The choice silencing `row` now ("coverage" / "list"), or None: it is lit (`QUIET`)."""
    modes = QUIET.get(row.id)
    if not modes:
        return None
    if "speech" in modes:
        return next((mode for mode in modes if SPEECH[mode] in (ctx or ())), None)
    if "spoilers" in modes:
        from app.connect.sentences import spoilers_of, NONE
        return "spoilers" if spoilers_of(settings) == NONE else None
    mode = chosen(settings, language, ctx)
    return mode if mode in modes else None


_JUNBAN = _module("modules.junban")
_JUNBAN_ON = _all(_JUNBAN, _on("enable_junban"))


def _card_shows(settings, language, ctx):
    """S8: Card look's card — with 順 Junban on, or without its module (his card as it is, nothing to press). With the
    module here and switched off it hides, so the chapter's stone still lands on 順's switch (716d6ffc)."""
    return "modules.junban" not in ctx or _JUNBAN_ON(settings, language, ctx)


def _card_or_front(settings, language, ctx):
    """CARD-BUILD: the card shows as S8 says (`_card_shows`) — or, with 順 off, while *front* has a choice to show under
    it (Connect on, its profile marking both card types: the chapter's `card_types`)."""
    return _card_shows(settings, language, ctx) or (_CONNECT(settings, language, ctx) and "card_types" in ctx)


def _first_applies(settings, language, ctx):
    """Q31: whether *Idioms and set phrases* takes part in Junban's reorder — Junban's own rule
    (`reposition.first_applies`, the one its run asks: Japanese, no *Only words marked*
    pick); Junban absent or failing: never (the rows hide)."""
    try:
        from modules.junban.reposition import first_applies
        return bool(first_applies(settings, language))
    except Exception:
        return False


_JUNBAN_FIRST = _all(_JUNBAN_ON, _first_applies)


def _off_list(settings):
    """Kyou-MO: the switch for your own cards not on the list as Junban reads it (`unlisted.choice`: 3.0.17's keys
    while it is unset); "leave" when Junban is absent or failing."""
    try:
        from modules.junban import unlisted
        return unlisted.choice(settings)
    except Exception:
        return "leave"


def _aside(settings, language, ctx):
    return _off_list(settings) == "aside"


ASIDE_TICKS = ("junban_later_flag", "junban_later_suspend")


def _off_list_set(settings):
    """Has the learner (or setup) written the switch itself? Unset, `unlisted.choice` reads 3.0.17's keys."""
    return str(value_of(settings, "junban_off_list") or "").strip().lower() in ("leave", "back", "aside")
_CONNECT = _on("connect_enabled")
_KOE = _all(_module("modules.koe"), lambda settings, language, ctx: "koe_revealed" in ctx)
_YOUTUBE = _module("modules.youtube_downloader")
# UKAI-TIDY Q3 / Q4 (Sonic's yes, 2026-12-17; visibility only): Ukai's sub-rows only while it is paired (the page's
# "ukai_paired", `SettingsPage.set_ukai_paired`: before, nothing acts on them); the short watch only while Ukai's YouTube
# add isn't Off here (it acts only on the videos Ukai added by itself)
_UKAI_PAIRED = _all(_module("ukai_on"), _module("ukai_paired"))
_UKAI_SHORT_WATCH = _all(_UKAI_PAIRED, _ja,
                         lambda settings, language, ctx: value_of(settings, "ukai_youtube_add") != "off")
# Row 13 (laptop fixes): a tool's rows wait until the page's look finds it. *Make cards for me* by the one answer the
# wizard, *Needs you* and Anki Miner's card share (`services.tools_found.make_cards_shown`, B2-7): Anki Miner found, or
# the switch on already (its way off; the switch's own value, `connect_enabled`); without Anki Miner and off, one line
# says what it needs (the wizard's ORDER_OFF, IK-14)
def _connect_switch(settings, language, ctx):
    level = tools_found.INSTALLED if "miner_found" in ctx else tools_found.MISSING
    return tools_found.make_cards_shown(level, _CONNECT(settings, language, ctx))


# S11: *Updates*, one choice over two keys — the check (`settings_manager.update_check_on`: off sends no request) and
# *Update automatically* under it. Off writes the check alone (the other is kept for the day it is back on)
UPDATES = {"off": {"update_check_enabled": False},
           "tell": {"update_check_enabled": True, "auto_update_enabled": False},
           "auto": {"update_check_enabled": True, "auto_update_enabled": True}}


def updates_choice(settings):
    """*Updates* as the check reads it: "off" while the check is off, else "auto" or "tell" by *Update automatically*
    (its default on, as `services.updates` reads it)."""
    if not settings_manager.update_check_on(settings):
        return "off"
    auto = settings.get("auto_update_enabled", True) if hasattr(settings, "get") else True
    return "auto" if auto is not False else "tell"


def _needs_miner(settings, language, ctx):
    return "looked" in ctx and not _connect_switch(settings, language, ctx)


# --- the review loop's moves (Mado-LT) ------------------------------------------------------------------------------ #
MOVE_FLAGS = tuple(range(1, 8))             # Anki's flags 1 … 7 (red, orange, green, blue, pink, turquoise, purple)
# S12: switches whose On writes their key's False — *Your own cards first* over `junban_order_all` (Junban reads only
# True as "in your list's order", `modules/junban/connect.py`)
FLIPPED = frozenset({"junban_order_all"})
MOVE_ROWS = ("loop_swap_flag", "loop_ignore_flag", "known_from_anki")     # the three move cards, in order (S10: r7's)


def taken_flags(row, settings):
    """The picks `row` can't take now: the flags the other moves hold (as the reader reads them, `move_flags`) —
    Known's as its terms ("flag:3"), Swap's and Ignore's as numbers."""
    flags = review_loop.move_flags(settings)
    known = set(known_signal.terms(settings))
    if row.id == "known_from_anki":
        return {f"flag:{n}" for n in flags.values()}
    return {int(t[5:]) for t in known if t.startswith("flag:")}


def flag_swap(row, settings, new):
    """S10: Swap's or Ignore's pick of `new` -> the changes to write: the move's flag, and — `new` being the other
    move's (as the reader reads it, or as the file holds it) — the other move takes this one's flag (one job per flag,
    `review_loop.move_flags`; never shared). Only what moves is written ({} for this move's own flag). ValueError for
    a flag *I know it* holds, or not one of Anki's seven."""
    if row.id not in FLAG_KEYS_OF:
        raise ValueError(f"not a move's flag: {row.id}")
    if isinstance(new, bool) or new not in MOVE_FLAGS or new in taken_flags(row, settings):
        raise ValueError(f"not a choice of {row.id}: {new!r}")
    flags = review_loop.move_flags(settings)
    mine, other = FLAG_KEYS_OF[row.id]
    keys = review_loop.FLAG_KEYS
    out = {}
    if value_of(settings, keys[mine]) != new:
        out[keys[mine]] = new
    # the other's written too when it takes this one's flag — or when the file says other than the reader reads (a
    # hand-edited clash or non-flag): the move the learner didn't touch keeps the flag it acted on
    if flags[other] == new or value_of(settings, keys[other]) != flags[other]:
        out[keys[other]] = flags[other] if flags[other] != new else flags[mine]    # (the reader's two differ)
    return out


FLAG_KEYS_OF = {"loop_swap_flag": (review_loop.SWAP, review_loop.IGNORE),
                "loop_ignore_flag": (review_loop.IGNORE, review_loop.SWAP)}


# --- the rows ------------------------------------------------------------------------------------------------------ #
def _row(id_, section, kind, keys=(), options=None, adv=False, group=None, sub=False, when=None, door=(), reaches=(),
         target=None, bounds=None):
    label, help_, tip, words = S.ROWS[id_]
    return Row(id_, section, kind, tuple(keys), label, help_, tip, words, options, adv, group, sub, when, tuple(door),
               tuple(reaches), target, bounds)


def _drawn(settings, language, ctx):
    return True


def _picture(chapter, when=_never):
    """A chapter's picture (S2): the first row of its block, a slot its chapter file fills (`FILLED_BY`). Hidden until
    that file lands and gives it a `when` (`_drawn`: always); it holds no setting."""
    return Row(f"{chapter}_picture", chapter, "custom", (), S.QUESTIONS.get(chapter, S.SECTIONS[chapter]), "", "", "",
               None, False, None, False, when, (), (), None, None)


def _shows(row):
    """A chapter's picture shown (its chapter file has landed and fills it)."""
    return row._replace(when=None)


PICTURES = tuple(f"{chapter}_picture" for chapter in CHAPTERS)

# --- Card look's chips (S8): Backfill's fills and 順's marks as one row, its value the chips pressed in ---------------- #
CARD_ADDS = "card_adds"
FILLS_KEY, MARKS_KEY = "junban_backfill_fills", "junban_tag_markers"
MARKS = "marks"


def card_chips(language):
    """The chips a library in `language` shows, in r7's order: Backfill's fills that work in it (`backfill.FILLS`:
    Chinese has Patterns and Examples), then Marks. () without the module."""
    try:
        from modules.junban import backfill
    except ImportError:
        return ()
    return tuple(fill.key for fill in backfill.FILLS if language in fill.languages) + (MARKS,)


def _card_picks(settings, language):
    held = _held(settings, FILLS_KEY, language)
    shown = card_chips(language)
    return [key for key in shown if key in held or (key == MARKS and value_of(settings, MARKS_KEY) is True)]


def _card_writes(settings, language, picks):
    """{fills: the list, marks: bool} for the chips `picks`: a fill this language doesn't show (Readings in a Chinese
    library) or a hand-edited one is kept as the file holds it."""
    picks, shown = set(picks or ()), card_chips(language)
    held = _held(settings, FILLS_KEY, language)
    try:
        from modules.junban import backfill
        order = list(backfill.FILL_KEYS)
    except ImportError:
        order = []
    kept = [key for key in held if key not in shown]
    fills = [key for key in order if (key in picks and key in shown) or key in kept] + \
        [key for key in kept if key not in order]
    return {FILLS_KEY: fills, MARKS_KEY: MARKS in picks}


def _chapter_words(*tables):
    """S11 (BUILD-PLAN § 5.2 call 19): a chapter file's own strings table laid over `settings_strings`' (its `ROWS`,
    `OPTIONS`, `OPTION_TIPS`), so every reader of a row's words reads them where it always did."""
    for table in tables:
        for name in ("ROWS", "OPTIONS", "OPTION_TIPS"):
            getattr(S, name).update(getattr(table, name, {}))


_chapter_words(SHELF)


ROWS = (
    # S2 (the Settings revamp, BUILD-PLAN § 2): one block per chapter, in the r7 order — a chapter's slice edits only its
    # own block. In each: its picture (empty until its chapter file lands), the rows in sight, then the fold (`adv`).
    # ── know: *Where are the words you already know?* ────────────────────────────────────────────────────────────── #
    _picture("know", _drawn),
    _row("anki_connection", "know", "status"),
    # one road, its rows under it
    _row("known_road", "know", "choice", options=("anki", "import")),
    _row("anki_decks", "know", "door", sub=True, when=_road("anki"), door=("anki",),
         reaches=("anki_sync_decks", "anki_sync_fields")),
    # S5: *Start from a list* — a head start beside Anki (r7), on either road
    _row("known_import", "know", "door", sub=True, door=("migaku", "jiten", "apkg_known")),
    _row("anki_sync_auto", "know", "toggle", ("anki_sync_auto",), adv=True, when=_road("anki")),
    _row("anki_auto_generate", "know", "toggle", ("anki_auto_generate",), adv=True, when=_road("anki")),
    _row("words_to_leave_out", "know", "door", adv=True, door=("word-lists",)),

    # ── level: *How rare is too rare?* (New words a day went to *New cards a day*: G1.2-5) ─────────────────────────── #
    _picture("level"),
    _row("level", "level", "slider", ("logic.selection.band", "logic.selection.auto")),
    # Kantan-MO (ROLES.md: the list's): one study order for Connect, 順 and the journey (順's *Order* moved here)
    _row("study_order", "level", "choice", ("study_order",), options=("content", "priority")),
    # WL-4 (WHITELIST § 3.1, Q7): *Choose words by* Level · Coverage % · Word list, each language its own; one sub-row
    # shows for the choice — Coverage %'s target, or the list's own row (drawn by `settings_word_list`)
    _row("strategy", "level", "choice", ("strategy_by_language",), options=settings_manager.STRATEGIES, adv=True),
    # COVERAGE-SENT: the share of sentences with no new word (the row keeps its id: its strings, its reveal)
    _row("target_coverage", "level", "number", ("sentence_target_by_language",), adv=True, sub=True, when=_coverage,
         bounds=(1, 100)),
    _row("word_list", "level", "custom", adv=True, sub=True, when=_list),
    _row("min_count", "level", "number", ("logic.selection.min_count",), adv=True, bounds=(1, None)),
    # HOURS-REAL (PROVISIONAL words): books count at the learner's reading speed in the readout's hours
    _row("chars_per_minute", "level", "number", ("logic.selection.chars_per_minute",), adv=True, bounds=(30, 3000)),
    _row("minutes_per_file", "level", "number", ("logic.selection.minutes_per_file",), adv=True, bounds=(1, None)),
    _row("auto_max_words", "level", "number", ("logic.selection.auto_max_words",), adv=True, bounds=(1, None)),

    # ── words: *What counts as one word?* (05 §5.7: the script and a show's own names for Chinese, Ignore names and
    # the songs for both, the rest Japanese only) ──────────────────────────────────────────────────────────────────── #
    _picture("words", _drawn),
    _row("ignore_names", "words", "toggle", ("logic.ignore_names",)),         # both languages
    _row("phrase_rows", "words", "toggle", ("logic.phrase_rows",), when=_ja),
    _row("count_song_lyrics", "words", "toggle", ("logic.count_song_lyrics",)),         # Kotoba-OP: both languages
    _row("zh_script", "words", "choice", ("zh_script",), options=("asis", "s", "t"), adv=True, when=_zh),
    _row("paren_readings", "words", "choice", ("logic.paren_readings",), options=("hiragana", "any", "off"), adv=True,
         when=_ja),
    _row("names_katakana", "words", "toggle", ("logic.names_katakana",), adv=True, when=_ja),
    _row("names_recurring", "words", "toggle", ("logic.names_recurring",), adv=True, when=_ja),
    _row("names_kanji", "words", "toggle", ("logic.names_kanji",), adv=True, when=_ja),
    _row("names_work_terms", "words", "toggle", ("logic.names_work_terms",), adv=True, when=_ja),
    _row("names_zh_terms", "words", "toggle", ("logic.names_zh_terms",), adv=True, when=_zh),
    _row("phrases_and_titles", "words", "toggle", ("logic.phrases_and_titles",), adv=True, when=_ja),
    _row("pronoun_bases", "words", "toggle", ("logic.pronoun_bases",), adv=True, when=_ja),
    _row("exclude_single", "words", "toggle", ("exclude_single",), adv=True, when=_ja),
    _row("how_parsing_works", "words", "link", adv=True),

    # ── focus: *What are you practicing?* ─────────────────────────────────────────────────────────────────────────── #
    _picture("focus"),
    # SOURCE-PREF: *Sentences from*, a line per kind of content and the presets (`SOURCE_PRESETS`), with *Spoken words
    # count double* (Japanese only) — one row, its two keys
    _row("sentence_sources", "focus", "levels", ("logic.sentence_sources", "logic.sentence_sources_spoken")),

    # ── line: *Which line goes on your card?* ─────────────────────────────────────────────────────────────────────── #
    _picture("line"),
    # Kantan-SD (the mining model's sentence dial; PROVISIONAL words): which sentence each card is cut from
    _row("connect_sentence_dial", "line", "choice", ("connect_sentence_dial",), options=("best", "nearest"),
         when=_CONNECT),
    # J-SET: *Up to* is *Sentences per word* (the old `max_contexts` row's key, 1–10 or All: table Q3, Q8)
    _row("sentences_per_word", "line", "select", (J.SENTENCES,), options=J.SENTENCE_CHOICES, adv=True),
    _row("ensure_audio_example", "line", "toggle", ("ensure_audio_example",), adv=True),

    # ── length: *Which length do you like most?* ──────────────────────────────────────────────────────────────────── #
    _picture("length"),
    _row("sentence_length", "length", "range", ("logic.context.min_chars", "logic.context.preferred_max_chars"),
         bounds=(0, None)),
    _row("max_chars", "length", "number", ("logic.context.max_chars",), bounds=(20, None)),     # (Short's top: S12)

    # ── spoil: *Spoilers on your cards?* ──────────────────────────────────────────────────────────────────────────── #
    _picture("spoil"),
    # SPOILER-SAFE (Sonic 2026-12-08): *Spoilers* — how far past what you've watched a chosen sentence may come from
    _row("spoilers", "spoil", "choice", ("logic.spoilers",), options=("allowed", "next", "none")),
    _row("keep_watched", "spoil", "custom"),                       # W-1: the library's option, a toggle the store draws

    # ── card: *How should your card look?* (Backfill, with modules/junban; hides with Junban's switch, as in 2.4: N3) ─ #
    # S8 (r7; DESIGN-LANGUAGE § 2.2): one card — his newest, or the sample — drawn by `settings_ch_cards`, shown with 順
    # on or without its module (`_card_shows`); *Surasura adds* as chips; *into* and *when* as two tiles each
    # 66 a (Sonic 12-19; CARD-BUILD, CARD-PICK 1 A): *front* — the card Anki Miner makes, the audio card or the
    # sentence card (its profile's `card_type`, read and written by Surasura's own setup: `anki_miner_setup.card_type`
    # / `set_card_type`) — is no row: a small switch under the card, the chapter's own (`settings_ch_cards`), so the
    # rows beside the card stand as before; it shows with Connect once that profile's note type marks both
    # ("card_types", the chapter's read), the card with it even while 順 is off. No settings key: Anki Miner's profile
    # holds it; its words find the chapter through *Surasura adds* (`settings_ch_cards_strings.ROWS`)
    _picture("card")._replace(when=_card_or_front),
    _row(CARD_ADDS, "card", "tablets", (FILLS_KEY, MARKS_KEY), when=_JUNBAN_ON),
    # PITCH-BUILD (PROVISIONAL words): every word of the sentence in its pitch colour — Pitch's own choice, gone with its
    # chip (Backfill reads it only then: `backfill._colours`)
    _row("junban_sentence_pitch", "card", "choice", ("junban_sentence_pitch",), options=("word", "sentence"), sub=True,
         when=_all(_JUNBAN_ON, _ja, lambda settings, language, ctx: "pitch" in _held(settings, FILLS_KEY, language))),
    _row("junban_backfill_replace", "card", "choice", ("junban_backfill_replace",), options=(False, True),
         when=_JUNBAN_ON),
    _row("junban_auto_backfill", "card", "choice", ("junban_auto_backfill",), options=(True, False), when=_JUNBAN_ON),
    # a9.1: Backfill's window has one door, here (it had three: the deck, Preview, the fields)
    _row("junban_backfill_cards", "card", "choice", ("junban_backfill_cards",), options=("all", "new"), adv=True,
         when=_JUNBAN_ON, door=("backfill",),
         reaches=("junban_backfill_deck", "junban_backfill_fields", "junban_backfill_note_languages")),
    _row("connect_send_grammar", "card", "toggle", ("connect_send_grammar",), adv=True, when=_CONNECT),
    # Zh-C (CLAUDE.md §1): Chinese cards' word audio — the word sent to Google — only while this is on
    _row("connect_zh_word_audio", "card", "toggle", ("connect_zh_word_audio",), adv=True, when=_all(_CONNECT, _zh)),
    # AUDIO-FILL (3.0.21, Sonic § 106 decisions 9 + 10; PROVISIONAL words): *Add sound* — real sound on every card
    # that can get it now, its count beside it (`card_sound.counted`) — and *Remove all AI audio…* (count first, then
    # the sheet; a copy kept, Undo in the toast). Real sound needs no AI voice: both languages; the AI's row, Japanese
    _row("card_sound_add", "card", "custom", adv=True, when=_CONNECT),
    _row("card_sound_remove_ai", "card", "custom", adv=True, when=_all(_CONNECT, _ja)),
    # IK-4: ✦ ⚖ 📖 as glyph tablets, each picked one ticked (Q31's rule: never a choice's vein)
    _row("junban_only_markers", "card", "tablets", ("junban_only_markers",), options=("star", "lopsided", "reading"),
         adv=True, when=_JUNBAN_ON),
    # FRICTION-SETTINGS C13 (PROVISIONAL; the lead's ruling): one switch writes the rank into the layout's *Frequency*;
    # *Field* only for a note type of the learner's own, whose field they named already (`_own_rank_field`). FreqSort,
    # the number Anki sorts new cards by, keeps its own row, off by default: it never changes along with the rank
    _row("junban_write_frequency", "card", "toggle", ("junban_write_frequency",), adv=True, when=_JUNBAN_ON),
    _row("junban_frequency_field", "card", "text", ("junban_frequency_field",), adv=True, sub=True,
         when=_all(_JUNBAN_ON, lambda settings, language, ctx: _own_rank_field(settings))),
    _row("junban_write_freqsort", "card", "toggle", ("junban_write_freqsort",), adv=True, when=_JUNBAN_ON),
    _row("junban_tag", "card", "text", ("junban_tag",), adv=True, when=_JUNBAN_ON),

    # ── ahead: *How far ahead should cards be ready?* ─────────────────────────────────────────────────────────────── #
    # S10 (r7): Ahead's three starts, drawn by `settings_ch_flags` through setup's own writes (`START_SIZES`); the
    # three values they write sit in the fold, for a hand-set start
    _picture("ahead")._replace(when=_CONNECT),
    _row("connect_enabled", "ahead", "custom", ("connect_enabled",), when=_connect_switch),  # P5: Connect's switch
    _row("connect_needs_miner", "ahead", "status", when=_needs_miner),                       # row 13: until it's found
    _row("new_cards_a_day", "ahead", "custom", ("words_per_day",), bounds=(0, None)),       # P9: Anki's own value
    _row("connect_open_anki", "ahead", "choice", ("connect_open_anki",), options=(False, True), when=_CONNECT),
    # S10: the three values the starts write, in the fold — a hand-set start lights no tile
    _row("mine_line", "ahead", "custom", adv=True, when=_CONNECT),       # P6: the store's line
    # PRESTUDIED-MINE (3.0.20, Sonic § 101 2; PROVISIONAL words): Connect waits for the journey's pre-studied mark
    _row("connect_prestudied_only", "ahead", "toggle", ("connect_prestudied_only",), adv=True, when=_CONNECT),
    _row("connect_backlog_cap", "ahead", "number", ("connect_backlog_cap",), adv=True, when=_CONNECT,
         bounds=(0, 5000)),
    # SETTINGS-PASS (3.0.22, PROVISIONAL words): *While cards are made* — how hard Anki Miner works, one choice for what
    # *Clips cut at once* and App › Beta's *Run Anki Miner at low priority* asked (`settings_manager.card_pace`)
    _row("new_cards_from", "ahead", "custom", adv=True),        # Kyou-A: the library's option, a switch the store draws
    # ANKI-PROFILE (PROVISIONAL words): the Anki profile the cards go to, and *Use “B” from now on* while another is open
    _row("anki_profile", "ahead", "status", adv=True, when=_CONNECT),
    # Q29: *Your own cards first* — and, under it, the tag that marks them (it keeps them from being suspended either
    # way, so it is never greyed). S12 (Sonic 2026-12-16): one switch, on — On writes False (first), Off True (`FLIPPED`)
    _row("junban_order_all", "ahead", "toggle", ("junban_order_all",), adv=True, when=_all(_CONNECT, _JUNBAN)),
    _row("connect_trust_timing", "ahead", "toggle", ("connect_trust_timing",), adv=True, when=_CONNECT),
    # Michi-T1 (Sonic 2026-11-17; PROVISIONAL words): every episode's audio heard before its cards, in the fold
    _row("connect_spot_every_episode", "ahead", "toggle", ("connect_spot_every_episode",), adv=True, when=_CONNECT),
    # Kantan-MO (the mining model, PROVISIONAL words): your level decides which words get cards; this makes cards for
    # every new word of an episode, past your level too (they count toward *Keep up to*) — *Words to make cards from*
    # retired
    _row("connect_every_word", "ahead", "toggle", ("connect_every_word",), adv=True, when=_CONNECT),
    # a7 (DIAGNOSIS 5): the library's own folders are always searched, so a folder here is only an extra —
    # SETTINGS-PASS: *Videos kept elsewhere* — VIDEO-FOUND: ▶ reads it too, so Connect's switch never hides it
    _row("connect_video_folders", "ahead", "list", ("connect_video_folders",), adv=True),
    # Kyou-SH2: *Tidy now* (PROVISIONAL) — FRICTION-SETTINGS (UXDEBT-CONNECT 13): only while *Keep up to* sets a limit
    # (0 is none: `tidy.over` never acts then, so the button could only say "nothing to tidy")
    _row("connect_tidy", "ahead", "action", adv=True, when=_all(_CONNECT, _capped)),
    _row("connect_remake", "ahead", "action", adv=True, when=_CONNECT),    # REMAKE: *Make my new cards again…*

    # ── flags: *In Anki, how do you tell Surasura?* ───────────────────────────────────────────────────────────────── #
    # Mado-LT (3.0.18; WL mock 04, PROVISIONAL words): the three moves, one formula each: the move = what you do to its
    # card in Anki. Known is *Count as known in Anki* (Kotoba-WS2: *Count suspended cards as known* folded in; one key,
    # always shown — with Make cards for me and Automation on, Connect's signal reads every card in the picked states,
    # off the known-words sync reads the studied ones, `anki_sync.counted_suspended`). Swap and Ignore: a suspended
    # card's flag, read only while Connect is on (`anki_sync.read_known_signal`); a flag one move holds is never
    # another's pick (`options`), and the reader decides what a clash means (`review_loop.move_flags`)
    _picture("flags"),
    # Mado-LT 4: a list, not three side by side — its longest words, and a held fourth (順's *5 minutes after*), set
    # side by side at Large text were wider than a small window's page: opening the fold widened the page past its
    # view (its right edge cut off) and laid and painted it all again
    _row("loop_swap_flag", "flags", "select", ("loop_swap_flag",), options=MOVE_FLAGS, when=_CONNECT),
    _row("loop_ignore_flag", "flags", "select", ("loop_ignore_flag",), options=MOVE_FLAGS, when=_CONNECT),
    # S10 (r7): Swap, Ignore, then *I know it* — each drawn by `settings_ch_flags` (a seven-flag picker; Suspended ·
    # Marked + ＋ flag), the rows keeping their kinds
    # FRICTION-SETTINGS (UXDEBT-CONNECT 12): only on the Anki road — its picks are read only in the decks chosen there
    # (the known-words sync's, and Connect's signal in the same decks: `anki_sync.read_known_signal`)
    _row("known_from_anki", "flags", "tablets", ("known_from_anki",),
         options=tuple(term for term, _label in settings_values.KNOWN), when=_road("anki")),
    # FS-2 (the full Swap, SCOPE § 4; PROVISIONAL words): what Swap gives the card — Swap's own setting (ROLES.md):
    # *Same card, new sentence* rewrites it in place, *A new card* is the simple Swap
    _row("swap_in_place", "flags", "choice", ("swap_in_place",), options=(True, False), adv=True, when=_CONNECT),
    # SWAP-KEEP (Sonic 2026-12-17; PROVISIONAL words): what Swap does to a card Surasura didn't make — ⏸ *Suspend it*
    # (the default: a new card, theirs suspended), ✎ *Edit it* (in place, kept as a backup); SWAP-ASK's *Ask* retired
    # (this tuple is `swap.NOT_OURS_CHOICES`); shown while *Swap gives* is *Same card* (with *A new card* every swap is ⏸)
    _row("swap_not_ours", "flags", "choice", ("swap_not_ours",), options=("suspend", "same"), adv=True, sub=True,
         when=_all(_CONNECT, _on("swap_in_place"))),
    # Kantan-B2 (PROVISIONAL): the words whose cards you deleted in Anki, never made again — each with *Allow again*
    _row("unmined_words", "flags", "door", adv=True, when=_CONNECT, door=("unmined-words",)),

    # ── library: *Where are your shows and books?* ────────────────────────────────────────────────────────────────── #
    # S11: the picture is your folders, one line each (`settings_ch_shelf.FolderList`)
    _shows(_picture("library")),
    # SRC W1b: the store's sources, read where they are; row 32: a summary here, the folders in their own window
    _row("library_folders", "library", "custom", door=("library-folders",)),
    # S11: *A new episode* — Joins its show · Waits in New arrivals, over the placing rules' two defaults (hato's and
    # your folders'); a learner's own rules light neither (*Your own*), the editor in the fold shows them
    _row("new_episode", "library", "custom"),
    # Sonic 2026-11-05 (the mock's rows): what ▶ opens a file with, what finishing does to its cards — each its name
    # on one line, its choices under it (`STACKED`); the program kept beside the choice (`PROGRAM_ROWS`)
    _row("finish_cards", "library", "choice", ("finish_cards",), options=settings_manager.FINISH_CARDS),
    # --- W3.2 L3: the covers' switch (01 §1.3 C1: off until the user says yes) and *Remove downloaded covers*
    _row("covers_download", "library", "toggle", ("covers_download",)),
    # --- end W3.2 L3
    _row("soon_line", "library", "custom", adv=True),                                       # P6: the store's line
    # New arrivals: one line per source, merged per key with the defaults (D30, RD-S16; a default's Wait is kept) —
    # S11: the full editor, in the fold under *A new episode*
    _row("placing_rules", "library", "custom", ("placing_rules",),
         options=("wait", "top", "after-show", "soon", "goal", "finished"), adv=True),
    _row("remove_downloaded_covers", "library", "action", adv=True),                # W3.2 L3 (S11: in the fold)
    _row("known_score", "library", "choice", ("known_score",), options=("words", "sentences"), adv=True),
    _row("target_language", "library", "choice", ("target_language",), options=LANGUAGES, adv=True),
    _row("open_video", "library", "choice", ("open_video",), options=("default", "program"), adv=True,
         reaches=("open_video_program",)),
    _row("open_book", "library", "choice", ("open_book",), options=("default", "program"), adv=True,
         reaches=("open_book_program",)),
    _row("split_books_by", "library", "choice", ("split_books_by",), options=("chapters", "even"), adv=True),
    _row("split_length", "library", "number", ("split_length",), adv=True, bounds=(1, None)),
    _row("use_every_core", "library", "toggle", ("use_every_core",), adv=True),      # K5 C4: big first reads
    _row("fresh_library", "library", "custom", adv=True),           # K7: the library set aside, the folders read again

    # ── journey: *How should a word look on your page?* (J-SET, SPEC §1.4; words PROVISIONAL) ────────────────────── #
    # The journey's eleven keys have one table, `journey_settings` (the keys, the choices, how an older value reads); the
    # page's ⚙ writes the same. The old page's own rows are gone — their keys stay in settings.json (`_V3_NOT_SHOWN`).
    _shows(_picture("journey")),                    # S11: a live word (`settings_ch_shelf.JourneyWord`)
    _row("journey_word_size", "journey", "choice", ("journey_word_size",), options=J.CHOICES["journey_word_size"]),
    _row("journey_sentence_size", "journey", "choice", ("journey_sentence_size",),
         options=J.CHOICES["journey_sentence_size"]),
    # DEF-SIZE (Sonic 2026-12-19; PROVISIONAL): the meanings' size, beside the word's and the sentences'; the page's
    # A− / A+ on its Meaning card write the same key. A menu, as *Sentences per word*: seven steps side by side are
    # wider than the column beside the chapter's picture
    _row("journey_meaning_size", "journey", "select", (J.MEANING_SIZE,), options=J.CHOICES[J.MEANING_SIZE]),
    _row("journey_pitch", "journey", "choice", ("journey_pitch",), options=J.CHOICES["journey_pitch"]),
    _row("journey_meanings", "journey", "choice", ("journey_meanings",), options=J.CHOICES["journey_meanings"]),
    _row("journey_source", "journey", "choice", ("source_display",),
         options=tuple(J.stored("source_display", v) for v in J.CHOICES["source_display"])),
    # J-WORTH: ×N, or every X hours beside it; the names say it and ×N suits most, so a plain row, in the fold
    _row("journey_word_worth", "journey", "choice", ("journey_word_worth",), options=J.CHOICES["journey_word_worth"],
         adv=True),
    _row("journey_theme", "journey", "choice", ("theme",),
         options=tuple(J.stored("theme", v) for v in J.CHOICES["theme"]), adv=True),
    _row("journey_keys", "journey", "choice", ("journey_keys",), options=J.CHOICES["journey_keys"], adv=True),
    _row("journey_first_meeting", "journey", "toggle", ("journey_first_meeting",), adv=True),
    _row("journey_focus_desk", "journey", "choice", ("journey_focus_desk",), options=J.CHOICES["journey_focus_desk"],
         adv=True),
    _row("open_app_mode", "journey", "toggle", ("open_app_mode",), adv=True),
    _row("word_search_enabled", "journey", "toggle", ("word_search_enabled",), adv=True, when=_ja),  # Nadeshiko
    _row("word_search_category", "journey", "choice", ("word_search_category",),     # FRICTION-SETTINGS: its switch's
         options=("all", "anime", "liveaction", "youtube"), adv=True, sub=True,       # sub-row, shown while it is on
         when=_all(_ja, _on("word_search_enabled"))),
    _row("line_player", "journey", "toggle", ("line_player",), adv=True),          # the journey's line player
    _row("anki_backlog_on_generate", "journey", "toggle", ("anki_backlog_on_generate",), adv=True, when=_anki_set_up),

    # ── app (no theme picker: one theme in 3.0, RS-1) ─────────────────────────────────────────────────────────────── #
    _picture("app"),
    _row("text_size", "app", "choice", ("text_size",), options=("S", "M", "L")),
    # S11: *Updates* — Off · Tell me · One click, one choice over the check and *Update automatically* (`UPDATES`)
    _row("updates", "app", "choice", ("update_check_enabled", "auto_update_enabled"), options=("off", "tell", "auto")),
    # BETA-CHANNEL: 🧪 *Test versions* under it, while the check is on; its ↩ Back door after a test update (live)
    _row("update_test_versions", "app", "toggle", ("update_test_versions",), sub=True, when=_checking_updates),
    _row("app_motion", "app", "choice", ("app_motion",), options=("follow", "full", "reduced")),
    _row("telemetry_enabled", "app", "toggle", ("telemetry_enabled",)),
    _row("version", "app", "custom", adv=True),                  # a9.1: the version, *Copy*
    _row("logs", "app", "custom", adv=True),                     # a9.1: *Data folder* · *Logs*, the one way to both
    _row("data_credits", "app", "custom", adv=True),
    _row("settings_file", "app", "custom", adv=True),            # a6: export / import, `settings_io`
    # Export (P11 wires the three actions)
    _row("sentence_dictionary", "app", "door", adv=True, door=("sentence-dictionary",)),
    _row("export_frequency_list", "app", "action", adv=True),
    _row("export_reading_words", "app", "action", adv=True),
    _row("export_sentence_list", "app", "action", adv=True),
    _row("sentence_dictionary_source", "app", "toggle", ("sentence_dictionary_source",), adv=True),
    _row("frequency_lists", "app", "door", adv=True, door=("frequency-lists",)),
    # a9.1 (Sonic: "a button for each that launches"): a block of its own, three buttons evenly across — the server's
    # invite, surasura.dev, the star ask's GitHub (never prompted), each in the browser (*Start over completely* went:
    # Content's *Sort again or start over…* offers it). Never a row of the group above it (`settings_page`)
    _row("surasura", "app", "links", options=("github", "discord", "website"), adv=True),

    # ── tools: today's Connections, 順's rows and the tools' own switches, as they were — a holding place on
    # settings/dev until the Tools screen takes them (S3's switch, S13–S15). 順's block first: its switch hides Card
    # look's rows above it, and the rows under it keep the page from sliding up (r2's headings over the rest) ──── #
    # Junban (with modules/junban; its rows follow the switch, Put Anki back stays: N3)
    _row("enable_junban", "tools", "toggle", ("enable_junban",), group="card_order", when=_JUNBAN),
    # a9.1: Junban's window has one door, here (it held *Preview order* on a row of its own too)
    _row("junban_scope", "tools", "choice", ("junban_scope",), options=("deck", "all"), when=_JUNBAN_ON,
         door=("junban",), reaches=("junban_deck", "junban_word_fields")),
    # Q31 (Japanese only); the unlocking word first is no switch since the mining model (Kyou-MO: always)
    _row("junban_phrases", "tools", "toggle", ("junban_phrases",), when=_JUNBAN_FIRST),
    # Kyou-MO (F24, PROVISIONAL words): one switch for your own cards not on the list — Leave · At the back · Set
    # aside (Surasura's are never set aside); under Set aside, what it does beside its tag
    _row("junban_off_list", "tools", "choice", ("junban_off_list",), options=("leave", "back", "aside"),
         group="not_on_list", when=_JUNBAN_ON),
    _row("junban_later_flag", "tools", "toggle", ("junban_later_flag",), sub=True, when=_all(_JUNBAN_ON, _aside)),
    _row("junban_later_suspend", "tools", "toggle", ("junban_later_suspend",), sub=True,
         when=_all(_JUNBAN_ON, _aside)),
    _row("junban_auto_reorder", "tools", "toggle", ("junban_auto_reorder",), when=_JUNBAN_ON),
    _row("junban_auto_actions", "tools", "toggle", ("junban_auto_actions",), when=_JUNBAN_ON),
    _row("put_back", "tools", "door", when=_JUNBAN, door=("put-back",)),
    _row("anki_miner", "tools", "custom", ("connect_anki_miner_path",), group="apps"),                  # P8: Anki Miner's card
    _row("practice_ai", "tools", "custom"),                    # A6 (H9): Copy, per AI app, for the practice server
    _row("practice_keep_rounds", "tools", "toggle", ("practice_keep_rounds",), sub=True),    # A6: saved rounds
    # Piyo on the phone (`app/piyo_phone`): only while this Surasura has it (`piyo_phone.available`);
    # a Japanese library only, as its packs are: out of sight, the listener is off too (`piyo_phone.wanted`)
    _row("piyo_phone", "tools", "toggle", ("piyo_phone",), sub=True, when=_all(_ja, _module("piyo_phone_on"))),
    _row("piyo_phone_link", "tools", "custom", sub=True, when=_all(_ja, _module("piyo_phone_on"), _on("piyo_phone"))),
    _row("piyo_phone_claude", "tools", "toggle", ("piyo_phone_claude",), sub=True,
         when=_all(_ja, _module("piyo_phone_on"), _on("piyo_phone"))),
    # VOICE-SETUP (3.0.21, Sonic § 108 10; PROVISIONAL): *Card sound* — the AI voice's row, still BETA: its switch, the
    # setup guide, *Voice*, *Made ahead for*, own packs, *Test again*, *Remove* (`modules.irodori.qt_settings`); a
    # Japanese library only (the voice reads Japanese)
    _row("ai_audio", "tools", "custom", ("enable_irodori", "irodori_card_voice", "card_sound_days"),
         group="in_surasura", when=_all(_module("modules.irodori"), _ja)),
    _row("enable_youtube_transcripts", "tools", "toggle", ("enable_youtube_transcripts",), when=_YOUTUBE),
    # a9.1: *Add from* went (Extract… and YouTube… are in + Add). PREVIEW-RETIRE (3.0.28, Sonic 12-17): the YouTube
    # preview's switch and its *Preview a video…* door went; a video's score moves to Ukai (UKAI-SCORE, spec pending)
    # YT3 (3.0.28, Sonic 12-13: on by default; PROVISIONAL words): a video with YouTube's automatic captions only waits
    # while Anki Miner's speech model hears it (`modules.youtube_downloader.hearing`); acts only with the risk tick on
    # and the large model already there (never downloads one), so the switch alone is enough here
    _row("youtube_hear_auto", "tools", "toggle", ("youtube_hear_auto",), when=_YOUTUBE),
    # LINE-SOUND (Sonic 12-26; on by default and its words PROVISIONAL): the journey's ▶ on a YouTube line, the video's
    # own sound kept (`modules.youtube_downloader.line_sound`); acts only with the risk tick on, so the switch is enough
    _row("youtube_line_sound", "tools", "toggle", ("youtube_line_sound",), when=_YOUTUBE),
    _row("hato", "tools", "status", group="houseki"),
    _row("ukai", "tools", "status", when=_module("ukai_on")),       # UKAI-S2: with the door's switch; under hato's name
    # UKAI-SETUP (3.0.28): Ukai ships inside Surasura — its browser buttons, its folder, the steps behind its ?
    _row("ukai_setup", "tools", "custom", when=_module("ukai_on")),
    # UKAI-YT-AUTO (PROVISIONAL words): Ukai's options, the same here and in Ukai (UKAI-SYNC-2WAY: the last change wins,
    # `modules/ukai/say.py`) — In Ukai (no say here yet), On, Off — and Y4's short watch, Surasura's own (0: never).
    # Train 146: in Ukai's panel (`settings_tools.ROWS_OF`; the revamp's seam), the three under → UKAI
    _row("ukai_badge", "tools", "choice", ("ukai_badge",), options=("ukai", "on", "off"), sub=True,
         when=_UKAI_PAIRED),
    # FRICTION-SETTINGS (UXDEBT-WEB 13): the clips are Connect's cards' — with Connect off none ever waits
    _row("ukai_auto_record", "tools", "choice", ("ukai_auto_record",), options=("ukai", "on", "off"), sub=True,
         when=_all(_UKAI_PAIRED, _CONNECT)),
    # FRICTION-SETTINGS (UXDEBT-WEB 10): the add fires only in a Japanese library (the door's NOT_JAPANESE)
    _row("ukai_youtube_add", "tools", "choice", ("ukai_youtube_add",), options=("ukai", "on", "off"), sub=True,
         when=_all(_UKAI_PAIRED, _ja)),
    _row("ukai_short_watch_minutes", "tools", "number", ("ukai_short_watch_minutes",), sub=True, bounds=(0, 60),
         when=_UKAI_SHORT_WATCH),
    # UKAI-WATCH-FIRST (on by default, PROVISIONAL words): a video studied with ▶ and watched to its end → ✓ Done and
    # its cards first in Anki (`modules/ukai/study.py` `finished_route`); Surasura's own, never synced with Ukai
    _row("ukai_watch_first", "tools", "toggle", ("ukai_watch_first",), sub=True, when=_UKAI_PAIRED),
    _row("jimaku", "tools", "status", when=_never),            # row 13: hidden until hato hands its key over
    _row("anilist", "tools", "status", when=_never),           # row 13: hidden until AniList's import is built
    _row("more_from_houseki", "tools", "status", when=_never),     # row 13: hidden until a tool is listed there
)
ROW = {row.id: row for row in ROWS}
# A row that stands stacked always (Sonic 2026-11-05: "One for the term and then a row or 2 for the buttons")
STACKED = ("open_video", "open_book", "finish_cards", "word_list",
           # S7: *Your sentences*' tiles are their chapters' pictures (`settings_ch_sentences`): across the row
           "sentence_sources", "connect_sentence_dial", "sentence_length", "spoilers",
           CARD_ADDS, "junban_backfill_replace", "junban_auto_backfill")    # S8: r7's name over its chips / tiles
# S12: value rows whose tiles are their chapter's picture (r7): the tiles alone across the slab — no name, ? or line
# over them (the slab's question and its ? say it; the control keeps the row's name and tip for a screen reader)
UNTITLED = ("sentence_sources", "connect_sentence_dial", "sentence_length", "spoilers")
# S11a: a chapter whose rows in sight are not one column (r7; `Slab.flow_main`): "beside" — its picture on the left,
# its rows on the right (picture above when the width can't hold both); "grid" — its rows two to a line, in order
# (one column when a row can't fit half). A chapter not named: one column.
MAIN_LAYOUT = {"card": "beside", "journey": "beside", "app": "grid"}    # (card: S12, L3's leftover)
# A choice row whose "program" choice opens a program kept in another key: row id -> that key (its path; the page's
# picker writes it, *Change…* picks again)
PROGRAM_ROWS = {"open_video": "open_video_program", "open_book": "open_book_program"}

# Every setting no row shows, and why (the test holds it to PLACED).
NOT_SHOWN = {
    "app_theme": "one theme in 3.0 (RS-1): no theme picker",
    "strategy": "every language's *Choose words by* until it has its own (`strategy_by_language`, WL-4 writes only "
                "that): what an older build reads, so a list never reaches it",
    "target_coverage": "retired (COVERAGE-SENT): the old word target, never written; an older build's, read by the move",
    "target_coverage_by_language": "retired (COVERAGE-SENT): the old word target, a language's own; read by the move",
    "sentence_target": "every language's Coverage % until it has its own (`sentence_target_by_language`)",
    "coverage_moved": "state: each language's word target moved over once (COVERAGE-SENT), and its one-time note",
    "whole_words_known": "state: the words made whole that were known by their pieces, marked known once, and the note",
    "onboarding_completed": "state: the first start's",
    "setup_seen": "state: the version whose setup pages were seen (the wizard, WZ-8)",
    "setup_passed": "state: the setup pages saved before setup finished (the wizard)",
    "known_from_anki_chosen": "state: written beside *Count as known in Anki*'s pick (Kantan-B3)",
    "sentence_length_chosen": "state: written beside *Length*'s pick once the sentence table is on (E-LENGTH)",
    "anki_sync_include_suspended": "retired (Kotoba-WS2): folded into *Count as known in Anki*, read once on load",
    "hints_seen": "state: the one-time hints shown, each per library (W-1's first watched mark)",
    "swap_in_place_chosen": "state: written beside *Swap gives*'s pick (FS-2), so the default's flip reaches the rest",
    "ukai_badge_at": "state: the time of the last change, here or in Ukai (UKAI-SYNC-2WAY: the newer wins)",
    "ukai_auto_record_at": "state: the time of the last change, here or in Ukai (UKAI-SYNC-2WAY: the newer wins)",
    "ukai_youtube_add_at": "state: the time of the last change, here or in Ukai (UKAI-SYNC-2WAY: the newer wins)",
    "ukai_chosen": "state: *Add Ukai to your browser* pressed (UKAI-SETUP; the press is its row): the door listens for "
                   "Ukai only after it or with a pairing; *Forget Ukai* clears it",
    "subs_with_hato": "the learner's one yes in Needs you (*Find them with hato*, NS-2; hato's card: 3.0.1's next step)",
    "subs_with_hato_zh": "the Chinese library's one yes in Needs you (*Find them with hato*, Zh-H)",
    "open_count": "state: a launch counter",
    "best_next_view": "state: *Best to mine next*'s switch, remembered (WL-5); the sheet is the library's, not a setting",
    "paused": "state: the circles paused with a click at the bar's bottom left (Mado-PZ), resumed the same way",
    "skipped_version": "state: its way back is App's *Offer <version> again*",
    "youtube_risk_acknowledged": "the downloader's own one-time ask",
    "bilibili_cookies": "the downloader's own ⋯ › bilibili.com sign-in (BILIBILI)",
    "bilibili_risk_acknowledged": "the downloader's own ⋯ › bilibili.com sign-in tick (BILIBILI)",
    "add_graduated_words": "retired with Graduate (D23)",
    "connect_mine_words": "retired by the mining model (Kantan-MO): Level + *Cards for every new word*; read once",
    "only_i_plus_one": "retired (SETTINGS-PASS, 3.0.22): the sentence score puts an i+1 line first already; read as off",
    "connect_clip_cuts": "retired (SETTINGS-PASS): folded into *While cards are made*; read once, while it is unset",
    "connect_low_priority": "retired (SETTINGS-PASS): folded into *While cards are made* (Quiet); read once, the same",
    "junban_order": "retired by the mining model (Kantan-MO): the list's *Study order*; read when it isn't saved",
    "index_pool_workers": "speed only: every file's tokens are the same either way",
    "koe_port": "settings.json only: the speech helper's port",
    "irodori_voice": "settings.json only: the AI voice's listening rounds' pack (the cards' voice: irodori_card_voice)",
    "irodori_default_voice": "settings.json only: the cards' voice when a line has no cue (a woman's)",
    "junban_show_tags": "settings.json only: Junban's show labels, off for a positions-only run",
    "junban_replan_preview": "2.x's preview: 3.0 writes the plan always",
    "junban_replan_language": "2.x's preview: 3.0 writes the plan always",
    # Kyou-MO (the mining model): folded into *Your own cards* (`junban_off_list`), read while it is unset, and by 2.x
    "junban_unlisted": "3.0.17's *Cards too rare for your list go*: read only while *Your own cards* is unset",
    "junban_later_tag": "3.0.17's tag tick: *Set aside* always tags; read only while *Your own cards* is unset",
    "junban_replan_deck": "2.x's preview: 3.0 writes the plan always",
    "logic.chunk_size": "settings.json only (A5)",
    "logic.weights.high": "settings.json only (A5)",
    "logic.weights.low": "settings.json only (A5)",
    "logic.weights.goal": "settings.json only (A5)",
    "logic.tiers.thresholds": "settings.json only (A5)",
    "logic.context.search_range": "settings.json only (A5)",
    "logic.context.max_extra": "settings.json only (A5)",
    "logic.context.recency_files": "settings.json only (A5)",
    "logic.sentence_boundaries.ja": "settings.json only (A5)",
    "logic.sentence_boundaries.zh": "settings.json only (A5)",
    "logic.gui.tooltip_delay": "dead: nothing reads it",
    "logic.priority_markers.priority_threshold": "settings.json only (A5)",
    "logic.priority_markers.priority_min": "settings.json only (A5)",
    "logic.priority_markers.lopsided_threshold": "settings.json only (A5)",
    "logic.selection.bands_ppm": "settings.json only (A5)",
    "logic.modality.target_hours": "settings.json only (A5)",
    "logic.modality.min_series": "settings.json only (A5)",
    "logic.modality.min_lib_count": "settings.json only (A5)",
    "logic.modality.min_library_series": "settings.json only (A5)",
    "logic.importer.split_overflow": "settings.json only (A5)",
}
NOT_SHOWN.update({key: "Reels: sunset (2026-09-22), excluded from every build" for key in (
    "enable_reels", "reels_context_cues", "reels_exclude_numerals", "reels_exclude_proper_nouns", "reels_ffmpeg_dir",
    "reels_gap_seconds", "reels_max_folder_gb", "reels_max_unknown", "reels_open_player", "reels_output_dir",
    "reels_subsync_path", "reels_words_per_part")})


# --- Journey v3 (J-SET; SPEC §1.4, the settings table and Sonic's answers 2026-11-22; words PROVISIONAL) ---------- #
# Its rows are the journey chapter's block (S2 wrote them in place of `_v3_rows`): *Up to* is *Sentences per word*
# (Card line's fold), and the old page's own rows are gone — their keys stay in settings.json, read by no page since the
# old page retired whole (WEBAPP-RETIRE, 3.0.29; the 2.x dashboard still writes them) (`_V3_NOT_SHOWN`).
_V3_ROWS = ("journey_pitch", "journey_meanings", "journey_source", "journey_first_meeting", "journey_word_size",
            "journey_sentence_size", "journey_meaning_size", "journey_theme", "journey_keys",
            "journey_focus_desk", "journey_word_worth")   # the page's ⚙ order (SPEC §1.4; Meaning size: DEF-SIZE)
_OLD_PAGE = "retired from Settings by journey v3 (Sonic 2026-11-22): the old page's, retired whole (WEBAPP-RETIRE)"
_V3_NOT_SHOWN = dict({
    "logic.inline_completed_files": _OLD_PAGE,
    "logic.hide_audio_button": _OLD_PAGE,
    "show_words_per_day": _OLD_PAGE,
}, **{key: "Speak sentences left the journey (D15): the shelved Koe module's own" for key in (
    "enable_koe", "koe_voice", "koe_model", "koe_style", "koe_temperature", "koe_daily_cap")})
NOT_SHOWN.update(_V3_NOT_SHOWN)
# FRICTION-SETTINGS (2026-12-18, Sonic: "what we don't want is clutter in the UI and too many options to pick"): rows a
# learner could only get wrong, or that already run by themselves — each key still read where it was
NOT_SHOWN.update({
    "anki_connect_url": "settings.json only (FRICTION-SETTINGS C11): AnkiConnect on 127.0.0.1 is the only address "
                        "Surasura asks (`anki_connect` refuses any other); a port change stays possible there",
    "anki_sync_delay_min": "settings.json only (FRICTION-SETTINGS C14): Anki's sync a minute after tomorrow's cards "
                           "change is right for everyone",
    "connect_anki_miner_profile": "settings.json only (FRICTION-SETTINGS C10): the profile Surasura makes itself "
                                  "(`connect/setup`); a typing slip only sent cards elsewhere",
    "connect_card_pace": "settings.json only (FRICTION-SETTINGS): automatic already — lighter on battery by itself",
    "junban_own_tag": "settings.json only (FRICTION-SETTINGS): found by itself after the first card Connect makes",
    "logic.automation": "settings.json only (FRICTION-SETTINGS C7): *Pause all* at the strip is the one switch — an "
                        "old file's off reads as all five paused (`settings_manager.paused`), its resume clears it",
})
# S2 (the chapters): three tunables with no place in a chapter, still read where they were
NOT_SHOWN.update({
    "journey_settle_s": "settings.json only (S2): how long the journey waits for a quiet moment before Anki syncs",
    "journey_settle_battery_s": "settings.json only (S2): the same wait on battery",
    "junban_chunk_size": "settings.json only (S2): how many cards Junban moves at once",
})


# --- reading ------------------------------------------------------------------------------------------------------- #
_DEFAULTS = []


def defaults():
    """The settings as `settings_manager` fills them in: the core defaults and each present module's."""
    if not _DEFAULTS:
        from app import settings_manager
        merged = copy.deepcopy(settings_manager.DEFAULT_SETTINGS)
        merged.update(copy.deepcopy(settings_manager._optional_module_defaults()))
        _DEFAULTS.append(merged)
    return _DEFAULTS[0]


def plain(value):
    """A plain, changeable copy of a settings value (the service's `get()` is frozen: `FrozenDict` / `FrozenList`)."""
    if isinstance(value, Mapping):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


def value_of(settings, key):
    """`key` as the settings hold it, else its default (`enable_koe`: absent is off)."""
    missing = object()
    found = _get(settings, key, missing)
    if found is missing:
        found = _get(defaults(), key, False if key == "enable_koe" else None)
    return found


def _decks(settings, language):
    decks = value_of(settings, "anki_sync_decks")
    return list((decks or {}).get(language) or []) if isinstance(decks, Mapping) else []


def _one(settings, key, language):
    """A key's value as its control shows it: a per-language key this language's entry; a key the journey's page
    shares as the page reads it (an old *Midnight* or *Zen Mode* is Night: `journey_settings.stored_now`)."""
    if key in ("theme", "source_display", "logic.context.max_contexts", "journey_meanings",   # Meanings: unchosen reads
               "meaning_size"):                     # a hand-edited 120 lights 115, as the page reads it (DEF-SIZE)
        from app.services import journey_settings
        return journey_settings.stored_now(settings, key)
    if key == "connect_backlog_cap":
        return settings_values.cap_of(plain(value_of(settings, key)), language)
    if key == "connect_video_folders":
        from app.connect import videos
        return videos.configured({key: plain(value_of(settings, key))}, language)
    if key == "strategy_by_language":           # WL-4: the language's own, else the top-level choice (`picks`' rule)
        from app import settings_manager            # (a local name in this function: below)
        own = value_of(settings, key)
        found = own.get(language) if isinstance(own, Mapping) else None
        if found not in settings_manager.STRATEGIES:
            found = value_of(settings, "strategy")
        return found if found in settings_manager.STRATEGIES else "freq"
    if key == "sentence_target_by_language":
        from app import settings_manager
        return settings_manager.sentence_target(settings, language)
    if key == "finish_cards":                   # L5 (54 b): as every finish reads it — an older "ask" is *Keep*
        from app import settings_manager            # (a local name in this function: below)
        return settings_manager.finish_cards(settings)
    if key == "connect_card_pace":              # SETTINGS-PASS: as Connect reads it, the two old keys while unset
        from app import settings_manager            # (a local name in this function: below)
        return settings_manager.card_pace(settings)
    found = plain(value_of(settings, key))
    if key == "known_from_anki" and isinstance(found, str):
        found = [found]
    if key == "junban_off_list":                # Kyou-MO: as Junban reads it, 3.0.17's keys while it's unset
        return _off_list(settings)
    if key == "junban_only_markers":            # IK-5: read as Junban reads it, one reader (a hand-edited "Star" is ✦)
        from app.anki_match import normalize_markers
        found = list(normalize_markers(found))
    if key == "placing_rules":                  # merged per key: a source not named keeps its default (SRC W1 fix)
        from app import settings_manager
        found = settings_manager.placing_rules(found)
    return found


def help_line(row, settings, language, ctx=None):
    """The line under `row`'s label now: its help, except a row the choice silences (`quiet`: *Off while … picks your
    words*, in sight; WL-4), *Count as known in Anki* with two states or more picked —
    then it names them, all at once (a7, DIAGNOSIS 3: an "and" that catches almost nothing is never silent) — and, while
    the sync's own *Count suspended cards as known* (not on screen with it, a9.1) counts more than the picks, it says so
    (set there before, or in the Anki window)."""
    mode = quiet(row, settings, language, ctx)
    if mode is not None and mode not in QUIET_ASIDE:
        return S.QUIET[mode]
    if row.id == "known_from_anki":
        held = set(value(row, settings, language) or ())
        picked = [t for t in row.options if t in held]                  # in the setting's order (`known_value`)
        names = S.OPTIONS[row.id]
        flags = [t for t in picked if t.startswith("flag:")]
        line = None
        if len(flags) > 1:                              # a card holds one flag: never two at once (A7S-7)
            line = S.KNOWN_FLAGS.format(flags=" + ".join(names.get(t, t) for t in flags))
        elif len(picked) > 1:
            line = S.KNOWN_ALL_OF.format(states=" + ".join(names.get(t, t) for t in picked))
        if held & set(known_signal.not_known_flags(settings)):  # the loop's Ignore / Swap flag: it counts no card
            line = S.KNOWN_RED_GREEN
        if line:
            return line
    if row.id == "connect_needs_miner":          # what it needs is a state, in sight; what you get behind its ? (S2)
        return S.NEEDS_MINER
    if row.id == "junban_scope" and value(row, settings, language) == "all":
        return S.JUNBAN_ALL_DECKS                # Kantan-T: in sight either way, so a choice never moves the page
    if row.id == "junban_scope":
        # Kantan-T (PROVISIONAL): the deck setup picked, named in sight — *Junban…* beside it changes it; this
        # language's deck only (`setup_wizard.junban_deck`: one recorded for the other language is none here)
        from app.services.setup_wizard import junban_deck
        deck = junban_deck(settings, language)
        return S.JUNBAN_DECK_LINE.format(deck=deck) if deck else S.JUNBAN_NO_DECK
    return row.help


def value(row, settings, language):
    """What `row`'s control shows: one key's value; several keys as {key: value}; a door its window's value for this
    language where it shows one (the decks); the road its side; None for a row that holds no setting."""
    if row.id == "known_road":
        return known_road(settings, language)
    if row.id == "anki_decks":
        return _decks(settings, language)
    if not row.keys:
        return None
    if _member(row):
        return row.options[0] in _held(settings, row.keys[0], language)
    if row.id == CARD_ADDS:
        return _card_picks(settings, language)
    if row.id in FLAG_KEYS_OF:                  # S10: the flag the reader acts on (`move_flags`), never a clash
        return review_loop.move_flags(settings)[FLAG_KEYS_OF[row.id][0]]
    if row.id in FLIPPED:                       # S12: a switch whose On is its key's False (as its reader reads it)
        return _one(settings, row.keys[0], language) is not True
    switch = row.kind == "toggle" or row.kind in ("tablets", "slider") and len(row.keys) > 1
    shown = {key: _one(settings, key, language) for key in row.keys}
    if switch:                  # a switch not in the defaults (the dashboard's `logic.hide_audio_button`) reads as off
        shown = {key: bool(v) if row.kind != "slider" or key.endswith(".auto") else v for key, v in shown.items()}
    return shown[row.keys[0]] if len(row.keys) == 1 else shown


def options(row, settings, language):
    """`row`'s choices as (value, label, line) — line "" where none: the level's bands, the sync's three and a held
    fourth (`settings_values.sync_choices`), each other choice from the strings table."""
    if row.kind == "slider":
        from app import word_selection
        return tuple((band, word_selection.band_label(band), "") for band in word_selection.BANDS_ORDER)
    if row.id == "anki_sync_delay_min":
        return tuple((v, label, "") for label, v in settings_values.sync_choices(value_of(settings, row.keys[0])))
    labels, lines = S.OPTIONS.get(row.id, {}), S.OPTION_LINES.get(row.id, {})
    if row.id == CARD_ADDS:                     # S8: the chips this language shows
        return tuple((key, labels.get(key, key), "") for key in card_chips(language))
    if row.id in MOVE_ROWS:                     # Mado-LT: a flag another move holds is never this one's pick (S10:
        taken = taken_flags(row, settings)      # the other move's is, Swap's and Ignore's swapped: `flag_swap`)
        return tuple((v, labels.get(v, str(v)), lines.get(v, "")) for v in (row.options or ()) if v not in taken)
    if row.id in PROGRAM_ROWS:
        labels = dict(labels, program=program_label(row, settings)[0])
    return tuple((v, labels.get(v, str(v)), lines.get(v, "")) for v in (row.options or ()))


def program(row, settings):
    """The program a `PROGRAM_ROWS` row keeps (its path, stripped), or "" — none chosen (or a hand-edited non-text)."""
    found = value_of(settings, PROGRAM_ROWS[row.id])
    return found.strip() if isinstance(found, str) else ""


def program_label(row, settings):
    """(label, tip) of a `PROGRAM_ROWS` row's "program" choice: the program's name (its file's, without .exe) and its
    path once one is chosen; before, *Choose a program…* and its own tip."""
    path = program(row, settings)
    if not path:
        return S.OPTIONS[row.id]["program"], S.OPTION_TIPS[row.id]["program"]
    return os.path.splitext(os.path.basename(path.replace("\\", "/")))[0] or path, path


def option_tips(row, settings):
    """{value: tip} of a choice's options: the strings table's, a program row's chosen program its path."""
    tips = dict(S.OPTION_TIPS.get(row.id, {}))
    if row.id in PROGRAM_ROWS:
        tips["program"] = program_label(row, settings)[1]
    return tips


_BY_SECTION = [None, {}]           # [the ROWS it was made from, section id -> its rows]: made once (a test swaps ROWS)


def rows(section_id):
    """The rows of a section, in order (a tuple: one look-up, never a walk of all of ROWS — the page asks it three times
    a section each time it shows one: SETTINGS-OPEN 2)."""
    if _BY_SECTION[0] is not ROWS:
        index = {}
        for row in ROWS:
            index.setdefault(row.section, []).append(row)
        _BY_SECTION[:] = [ROWS, {section: tuple(of) for section, of in index.items()}]
    return _BY_SECTION[1].get(section_id, ())


def visible(row, settings, language, ctx=frozenset()):
    """Whether `row` shows for this settings, language and context. A door row also needs its opener available — the
    page's to ask (`windows.available`)."""
    return row.when is None or bool(row.when(settings, language, ctx))


def sections(settings, language, ctx=frozenset()):
    """The sections with a row to show, in order."""
    return [section for section in SECTIONS if any(visible(row, settings, language, ctx) for row in rows(section.id))]


def installed_modules():
    """The optional modules found (a file look: a worker's call)."""
    found = set()
    for name in MODULES:
        try:
            if importlib.util.find_spec(name) is not None:
                found.add(name)
        except (ImportError, ValueError):
            pass
    return frozenset(found)


def doors():
    """Every opener name a row opens."""
    return {name for row in ROWS for name in row.door}


def pending(registered):
    """The doors a row opens that no opener in `registered` (the names of `windows.OPENERS`) holds yet: {name: who
    brings it}. Empty at release (S8)."""
    return {name: PENDING_OPENERS.get(name, "nobody") for name in sorted(doors() - set(registered))}


def reachable():
    """Every setting a row shows: the keys its control writes and the ones its door's window holds."""
    return {key for row in ROWS for key in row.keys + row.reaches}


# Kantan-T: a row whose line reads more than its own keys and reaches — *Which cards*' deck follows 順's recorded pair
# (`setup_wizard.junban_deck`: a deck recorded for the other language is no deck here)
LINE_READS = {"junban_scope": ("junban_replan_deck", "junban_replan_language"),
              # Mado-LT: the moves' picks leave out each other's flags (`options`), Known's line names a clash
              "known_from_anki": ("loop_ignore_flag", "loop_swap_flag"),
              "loop_swap_flag": ("loop_ignore_flag", "known_from_anki"),
              "loop_ignore_flag": ("loop_swap_flag", "known_from_anki")}


def lines_for(keys):
    """The ids of the rows whose line (`help_line`) reads any of `keys` beyond their own (`LINE_READS`)."""
    keys = set(keys)
    return [row_id for row_id, reads in LINE_READS.items() if keys & set(reads)]


def rows_for(keys):
    """The ids of the rows showing any of `keys` (a write's keys: which rows repaint)."""
    keys = set(keys)
    return [row.id for row in ROWS if keys & set(row.keys + row.reaches)]


def locate(target):
    """(section id, row id or None) for a reveal target: a chapter id, a section id from before S2 (`SECTION_MOVED`),
    a row id or a key; None when it is none."""
    target = SECTION_MOVED.get(target, target)
    target = ROW_MOVED.get(target, target)
    if any(section.id == target for section in SECTIONS):
        return target, None
    if target in ROW:
        return ROW[target].section, target
    found = rows_for([target])
    return (ROW[found[0]].section, found[0]) if found else None


def _fold(text):
    return unicodedata.normalize("NFKC", str(text or "")).casefold()


def _chapters_named(q):
    """The chapters `q` names (S3): a word of the chapter's name it begins (*spoil*, *card*), or whole words of its
    question that no other question holds (*too rare*: Level) — never *you*, *how* or *your*, which every question has."""
    if not q:
        return set()
    named = {id_ for id_ in CHAPTERS if any(word.startswith(q) for word in [_fold(S.SECTIONS[id_])]
                                             + _fold(S.SECTIONS[id_]).split())}
    words = re.compile(r"(?<!\w)" + re.escape(q) + r"(?!\w)")
    asked = {id_ for id_ in CHAPTERS if words.search(_fold(S.QUESTIONS.get(id_, "")))}
    return named | (asked if len(asked) == 1 else set())


def find(query, settings, language, ctx=frozenset()):
    """The ids of the visible rows whose label, help, search words, choice labels or door labels hold `query` (NFKC,
    case-folded); an empty query: every visible row. S3: a chapter's name or question typed finds its rows in sight
    (its fold's only where their own words match; `_chapters_named`)."""
    q = _fold(query).strip()
    found = []
    chapters = _chapters_named(q)
    for row in ROWS:
        if not visible(row, settings, language, ctx):
            continue
        if row.id in PICTURES and q and row.section not in chapters:
            continue                          # S11: a picture holds no words of its own — found with its chapter (below)
        if row.section in chapters and not row.adv:
            found.append(row.id)
            continue
        if q and row.id in PICTURES:          # (its words are its chapter's question: found by naming the chapter)
            continue
        labels = [label for _v, label, _l in options(row, settings, language)]
        # a9.1: a door's own words find its row too (one opener per window: *Preview a video…* is on its switch)
        labels += [(S.ROW_DOORS.get(row.id, {}).get(name) or S.DOORS.get(name, ("",)))[0] for name in row.door]
        text = " ".join([row.label, row.help, row.words] + labels)
        was = WAS_IN.get(row.id)              # S1: 順 Junban / Backfill find their old section's rows, and so does
        if was in S.SECTION_TAGS:             # its name typed past its first word (no flood on "order" or "cards")
            text = " ".join((text, S.SECTION_TAGS[was]))
            name = _fold(S.TAGGED_NAMES[was])
            if " " in q and name.startswith(q):
                text = " ".join((text, name))
        if not q or q in _fold(text):
            found.append(row.id)
    # S11 (Q4, Sonic 2026-12-15: a matching chapter shows whole, its picture too): a chapter with a row found brings its
    # picture, when the picture shows
    hit = {ROW[row_id].section for row_id in found}
    pictures = {f"{section}_picture" for section in hit} - set(found)
    pictures = {p for p in pictures if p in ROW and visible(ROW[p], settings, language, ctx)}
    return [row.id for row in ROWS if row.id in pictures] + found if pictures else found


# --- changing ------------------------------------------------------------------------------------------------------ #
def _number(row, new):
    n = int(new)
    low, high = row.bounds or (None, None)
    if low is not None:
        n = max(low, n)
    if high is not None:
        n = min(high, n)
    return n


def _merge(key, compute):
    """`update(file_dict)`: this language's entry re-applied onto the file's own value at write time (S1)."""
    def update(on_file):
        on_file[key] = compute(plain(on_file.get(key, value_of(defaults(), key))))
    return update


def _per_language(row, settings, language, new):
    key = row.keys[0]
    if key == "connect_backlog_cap":
        n = _number(row, new)
        if n == _one(settings, key, language):
            return {}, None
        def compute(current):
            return settings_values.cap_value(current, language, n)
    elif key in BY_LANGUAGE:                    # WL-4: {language: value}, only this language's entry written
        want = _number(row, new) if row.kind == "number" else new
        if row.kind != "number" and want not in settings_manager.STRATEGIES:
            raise ValueError(f"{row.id}: {want!r} is no choice")
        if want == _one(settings, key, language):
            return {}, None
        def compute(current):
            return {**(current if isinstance(current, Mapping) else {}), language: want}
    else:
        folders = [str(f) for f in (new or ()) if str(f).strip()]
        if folders == _one(settings, key, language):
            return {}, None
        def compute(current):
            return settings_values.folders_value(current, language, folders)
    return {key: compute(plain(value_of(settings, key)))}, _merge(key, compute)


def change(row, settings, language, new):
    """What a control's new value writes: `(changes, update)` — `changes` {key: value}, only the row's own keys and only
    those whose value isn't already what the settings hold (`{}` for none; a row holding no setting never writes; a
    *Count as known in Anki* pick carries `CHOSEN` beside it; with the sentence table on, a *Length* change writes both
    ends and `sentence_length_chosen`);
    `update` None, or for a per-language key the function that re-applies this language's entry onto the file's value at
    write time. `new` by kind: a bool, a value, a number; `range` a (low, high) pair; `tablets` the picks (a list
    value's values, or several bool keys' keys on — a {key: bool} dict too); `list` the items; the level a band name (a hand
    pick: Automatic goes off with it, S2) or {"logic.selection.auto": bool}; the placing rules (source, target) — Wait
    removes a source that has no default — or the whole {source: target} dict; Swap's or Ignore's the other's flag:
    both moves' flags, swapped (S10, `flag_swap`)."""
    if not row.keys:
        return {}, None
    if row.id in FLAG_KEYS_OF:
        return flag_swap(row, settings, new), None
    if row.keys[0] in PER_LANGUAGE:
        return _per_language(row, settings, language, new)
    if _member(row):
        key, held = row.keys[0], _held(settings, row.keys[0], language)
        want = _with_member(key, held, row.options[0], bool(new))
        return ({key: want} if want != held else {}), None
    wanted = _wanted(row, settings, language, new)
    current = value(row, settings, language)
    if row.id in FLIPPED:                           # (its key as held: the switch shows the other way round)
        current = not current
    if row.id == CARD_ADDS:                         # its value is the chips; what it writes is the two keys
        current = {FILLS_KEY: _held(settings, FILLS_KEY, language), MARKS_KEY: value_of(settings, MARKS_KEY) is True}
    if len(row.keys) == 1:
        current = {row.keys[0]: current}
    out = {key: v for key, v in wanted.items() if key in row.keys and current.get(key) != v}
    if row.id == "known_from_anki" and row.keys[0] in out:
        # Kantan-B3: a pick, never read as an old default again — written on every pick, even when the loaded settings
        # already say True: the old switch's fold sets it in memory only (Kotoba-WS2F, the keeper's F1)
        out[CHOSEN] = True
    if row.id in UKAI_SYNCED and out:              # UKAI-SYNC-2WAY: its change time beside it, the newer side wins
        out = settings_manager.ukai_stamped(settings, out)
    if row.id == "junban_write_frequency" and new and out:  # C13: the rank's field named when none is (blank
        held = value_of(settings, "junban_frequency_field")   # wrote nowhere: `touchup.options`); FreqSort never with it
        if not (isinstance(held, str) and held.strip()):
            out["junban_frequency_field"] = RANK_FIELD
    if row.id == "swap_in_place" and out:          # FS-2: a pick, never a first save's old default (`load_settings`)
        out[SWAP_CHOSEN] = True
    if row.id == "sentence_length" and out and plan_rules.SENTENCE_TABLE >= 1:
        # E-LENGTH: a Length set with the sentence table on is the learner's own, never read as the old default again —
        # the pair as the row shows it (one end changed must not leave the file's other end on an old default)
        out = {key: wanted[key] for key in row.keys}
        out[settings_manager.SENTENCE_LENGTH_CHOSEN] = True
    if row.id in ASIDE_TICKS and out and not _off_list_set(settings) and _off_list(settings) == "aside":
        # Kyou-MO: unset, the switch is read from 3.0.17's ticks — a tick changed under *Set aside* pins it, so the
        # untick never flips it to *Leave*
        out["junban_off_list"] = "aside"
    return out, None


def _member(row):
    """Whether `row` is one value of a list setting as its own switch (Q31: a few independent picks are switches, never
    tablets that read as a pick-one): a toggle naming its value in `options`."""
    return row.kind == "toggle" and bool(row.options)


def _held(settings, key, language):
    found = _one(settings, key, language)
    return list(found) if isinstance(found, (list, tuple)) else []


def _with_member(key, held, member, on):
    """`held` with `member` on or off: the switches' values in their rows' order, then any other value the file holds
    (hand-edited) as it was — never dropped."""
    order = [row.options[0] for row in ROWS if _member(row) and row.keys[0] == key]
    picked = (set(held) - {member}) | ({member} if on else set())
    return [v for v in order if v in picked] + [v for v in held if v not in order]


def _wanted(row, settings, language, new):
    """{key: the value `new` means} for `row` (before dropping what is already there)."""
    keys = row.keys
    if row.kind == "slider":
        if isinstance(new, Mapping):
            return {k: bool(v) if k.endswith(".auto") else v for k, v in new.items()}
        if new not in {band for band, _l, _ in options(row, settings, language)}:
            raise ValueError(f"not a level: {new!r}")
        return {keys[0]: new, keys[1]: False}
    if row.kind == "range":
        return {key: _number(row, n) for key, n in zip(keys, new)}
    if row.id == CARD_ADDS:
        return _card_writes(settings, language, new)
    if row.kind == "tablets" and len(keys) > 1:
        picked = new if isinstance(new, Mapping) else {key: key in set(new) for key in keys}
        return {key: bool(v) for key, v in picked.items()}
    if row.kind == "levels":                        # *Sentences from*: {lines key: {kind: level}, tick key: bool}
        if not isinstance(new, Mapping):
            raise ValueError(f"{row.id} takes {{key: value}}: {new!r}")
        return {keys[0]: source_lines(new.get(keys[0])), keys[1]: bool(new.get(keys[1]))}
    if row.kind == "custom" and len(keys) > 1:      # VOICE-SETUP: a row of its own controls (the AI voice's switch,
        if not isinstance(new, Mapping):            # voice and days): {key: value}, as `value` gives it
            raise ValueError(f"{row.id} takes {{key: value}}: {new!r}")
        return {key: v for key, v in new.items() if key in keys}
    if row.id == "updates":                         # S11: Off · Tell me · One click -> the two keys (`UPDATES`)
        if isinstance(new, Mapping):                # the two keys as `value` gives them
            return {key: bool(v) for key, v in new.items() if key in keys}
        if not isinstance(new, str) or new not in UPDATES:
            raise ValueError(f"not a choice of updates: {new!r}")
        return dict(UPDATES[new])
    key = keys[0]
    if row.id in FLIPPED:
        return {key: not bool(new)}
    if row.id == "known_from_anki":
        return {key: settings_values.known_value(set(new or ()))}
    if row.kind == "tablets":
        return {key: [v for v in row.options if v in set(new or ())]}
    if row.id == "placing_rules":
        from app import settings_manager
        rules = _one(settings, key, language)       # merged per key; a hand-edited non-dict: the defaults
        defaults = settings_manager.placing_rules()
        if isinstance(new, Mapping):
            rules = settings_manager.placing_rules(new)        # the whole dict, a source it leaves out its default
            picked = list(new.values())
        else:
            source, target = new
            if not isinstance(source, str) or not source.strip():
                raise ValueError(f"not a source: {source!r}")
            rules[source] = target
            picked = [target]           # another line's hand-edited target stays as written (rules.py skips it)
        unknown = [t for t in picked if t not in row.options]
        if unknown:
            raise ValueError(f"not a place: {unknown[0]!r}")
        # Wait takes a source out — but a source with a default keeps its Wait written, or its default comes back
        return {key: {source: target for source, target in rules.items() if target != "wait" or source in defaults}}
    if row.kind == "toggle" or key == "connect_enabled":
        return {key: bool(new)}
    if row.kind == "number" or key == "words_per_day":
        return {key: _number(row, new)}
    if row.kind == "text" or key == "connect_anki_miner_path":
        return {key: str(new or "").strip()}
    choices = [v for v, _label, _line in options(row, settings, language)]
    if choices and new not in choices:
        raise ValueError(f"not a choice of {row.id}: {new!r}")
    return {key: new}


# --- Fine-tune (Mado-EZA: EZ-4, EZ2-9; PROVISIONAL): a row's value now and by default, in words, and a reset ------- #
VALUE_KINDS = ("toggle", "choice", "cards", "select", "tablets", "list", "slider", "number", "range", "text",
               "levels")
# What *Reset section* never touches (EZ-4): usage counts, the update check, *Update automatically*, *Run things by
# themselves* and 順's own switch (each sends data or runs by itself: a reset never turns one back on), the language and
# every per-language value (the video folders, the cap). Each keeps its own dot and *back to it*.
RESET_KEEPS = frozenset({"telemetry_enabled", "update_check_enabled", "auto_update_enabled", "update_test_versions",
                         "logic.automation",
                         "enable_junban", "target_language"}) | frozenset(PER_LANGUAGE)


def holds_value(row):
    """Whether `row` is a value the page draws itself (a switch, a choice, a number…): one a dot, *back to it* and a
    reset read and write. A summary, status, custom, door or link row holds none; the road is the page's state."""
    return row.kind in VALUE_KINDS and bool(row.keys) and row.id != "known_road"


def control_value(row, settings, language):
    """`row`'s value as its control shows it and `change()` takes it: several switches as the keys on, a range as its
    (low, high)."""
    if row.id == "updates":             # S11: one choice over two keys
        return updates_choice(settings)
    found = value(row, settings, language)
    if row.kind == "tablets" and len(row.keys) > 1 and row.id != CARD_ADDS:
        return [key for key in row.keys if found.get(key)]
    if row.kind == "range":
        return tuple(found[key] or 0 for key in row.keys)
    if row.kind == "levels":            # as the score reads it: a kind or a level it doesn't know is Normal
        return {row.keys[0]: source_lines(found[row.keys[0]]), row.keys[1]: found[row.keys[1]] is True}
    return found


def default_value(row, language):
    return control_value(row, defaults(), language)


def is_default(row, settings, language):
    """Whether `row` shows its default (a row holding no value never reads changed; nor one whose hand-edited value
    can't be read: its control shows the default then, `SettingsPage._make_controls`)."""
    if not holds_value(row):
        return True
    try:
        if row.kind == "levels":        # *Sentences from*: changed while a line selects (the tick alone changes nothing)
            return source_preset(control_value(row, settings, language), language) == "all_normal"
        return control_value(row, settings, language) == default_value(row, language)
    except (ValueError, TypeError, KeyError, AttributeError):
        return True


def resets(row):
    """Whether *Reset section* puts `row` back: a value row holding none of `RESET_KEEPS`."""
    return holds_value(row) and not set(row.keys) & RESET_KEEPS


# A key whose default is "not chosen" (`settings_manager` keeps None for it): *Meanings* reads Yours, then English
# once Anki Miner's dictionaries are found, else English (`journey_settings.meanings_unchosen`). Putting it back clears
# the choice — never saves what the unchosen value reads today, which would then stay when the dictionaries change
# (rule 12: Reset = back to the default; JOURNEY-FIX, the lead 2026-12-01).
UNCHOSEN = frozenset({"journey_meanings"})


def unchoose(row, settings):
    """What putting back a row whose default is "not chosen" writes: {key: None} while a choice is saved, {} when none
    is — or None for every other row (its default is a value: `change` writes it)."""
    if row.id not in UNCHOSEN:
        return None
    key = row.keys[0]
    return {} if _get(settings, key) is None else {key: None}


def reset_changes(rows_, settings, language):
    """{key: default} putting back each of `rows_` that `resets` and isn't at its default — one row after another on
    what the ones before wrote, so two switches of one list make one list; an `UNCHOSEN` row's saved choice cleared
    (None), even one that reads as the unchosen value does today."""
    from app.services.settings import put, thaw
    work, out = thaw(settings), {}
    # S10: *I know it* before Swap and Ignore — its default frees a flag theirs may need (`flag_swap` refuses one it holds)
    for row in sorted(rows_, key=lambda r: r.id in FLAG_KEYS_OF):
        cleared = unchoose(row, work) if resets(row) else None
        if cleared is not None:
            for key in cleared:
                put(work, key, None)
                out[key] = None
            continue
        if not resets(row) or is_default(row, work, language):
            continue
        try:
            changes, _update = change(row, work, language, default_value(row, language))
        except (ValueError, TypeError):             # a value no default can replace in place: left as it is
            continue
        for key, v in changes.items():
            put(work, key, v)
            out[key] = plain(v)
    return out


def words_of(row, settings, language):
    """`row`'s value in a few words (a closed fold's line, a dot's default): On / Off, a choice's label, the picks, a
    number, a range, a list's count."""
    found = control_value(row, settings, language)
    labels = {v: label for v, label, _line in options(row, settings, language)}
    if row.kind == "toggle":
        return S.TOGGLE_STATE[bool(found)]
    if row.kind == "slider":
        words = labels.get(found[row.keys[0]], str(found[row.keys[0]]))
        return f"{words} · {S.LEVEL_AUTOMATIC}" if found[row.keys[1]] else words
    if row.kind == "range":
        return "–".join(str(n) for n in found)
    if row.kind == "list":
        return S.VALUE_COUNT.format(n=len(found)) if found else S.VALUE_NONE
    if row.kind == "tablets":
        return ", ".join(str(labels.get(v, v)) for v in found) if found else S.PICKED_NONE
    if row.kind == "text":
        return found or S.VALUE_NONE
    if row.kind == "number":
        return str(found)
    if row.kind == "levels":
        return S.SOURCE_PRESETS[source_preset(found, language)]
    return str(labels.get(found, found))


# --- the chapters' answers (S2): a word or two each, under the route's stones and in the list on hover -------------- #
def answers(settings, language, figures=None):
    """{chapter: its answer now} for every chapter (`CHAPTERS`; the route shows `ROUTE`'s eight, `route_answers`). Pure:
    settings and `figures` only, never a read — {"known": the known-words count, "folders": the library's folder count,
    "mine_line": the store's *Mine automatically* line}, each left out while unread (its chapter's answer then "")."""
    figures = figures or {}

    def said(row_id):                   # a hand-edited value its words can't read says nothing, never a crash or "None"
        try:
            found = control_value(ROW[row_id], settings, language)
            return "" if found is None else str(words_of(ROW[row_id], settings, language))
        except (ValueError, TypeError, KeyError, AttributeError):
            return ""
    a = S.ANSWERS
    out = {chapter: "" for chapter in CHAPTERS}
    if figures.get("known") is not None:
        out["know"] = a["know"].format(n=figures["known"])
    mode = chosen(settings, language)
    if mode == "freq":                  # the band; with *Automatic* on, `ANSWERS["level_auto"]`'s words round it
        band, *auto = said("level").split(" · ")
        out["level"] = a["level_auto"].format(band=band) if auto else band
    else:
        out["level"] = S.OPTIONS["strategy"].get(mode, "")
    try:
        preset = source_preset(control_value(ROW["sentence_sources"], settings, language), language)
    except (ValueError, TypeError, KeyError, AttributeError):
        preset = "all_normal"
    out["words"] = a["words_skip"] if value_of(settings, "logic.ignore_names") else a["words_learn"]
    out["focus"] = a["focus_custom"] if preset == "custom" else S.SOURCE_PRESETS[preset]
    out["line"] = said("connect_sentence_dial")
    out["length"] = said("sentence_length")
    out["spoil"] = said("spoilers")
    if value_of(settings, "enable_junban"):         # Card look's fills are 順's: off, nothing to say
        fills = len(_held(settings, "junban_backfill_fills", language)) + bool(value_of(settings, "junban_tag_markers"))
        out["card"] = a["card"].format(n=fills, when=a["card_auto" if value_of(settings, "junban_auto_backfill")
                                                      else "card_press"])
    if _CONNECT(settings, language, frozenset()):   # no cards made: no start to name
        out["ahead"] = _ahead(settings, language, figures.get("mine_line"))
    out["flags"] = " · ".join(filter(None, (said("loop_swap_flag"), said("loop_ignore_flag"))))
    if figures.get("folders") is not None:
        out["library"] = a["library_one"] if figures["folders"] == 1 else a["library"].format(n=figures["folders"])
    if said("journey_word_size") and said("journey_pitch"):
        out["journey"] = a["journey"].format(size=said("journey_word_size"), pitch=said("journey_pitch").lower())
    out["app"] = a["app"].format(size=said("text_size")) if said("text_size") else ""
    return out


def route_answers(settings, language, figures=None):
    """The route's eight answers, in its order: [(chapter, answer)] — Card look's the short one (`answers`)."""
    found = answers(settings, language, figures)
    if found["card"]:
        found["card"] = S.ANSWERS["card_short"].format(n=len(_held(settings, "junban_backfill_fills", language))
                                                       + bool(value_of(settings, "junban_tag_markers")))
    return [(chapter, found[chapter]) for chapter in ROUTE]


def ahead_start(settings, language, line):
    """S10: the start (setup's `START_SIZES`) the three values are — this language's cap, the store's line (`line`;
    None while unread: any), Pre-studied's switch — or None (a hand-set one: no tile lit)."""
    from app.services import setup_wizard
    try:
        cap = _one(settings, "connect_backlog_cap", language)
    except (ValueError, TypeError, AttributeError):
        return None
    prestudied = value_of(settings, setup_wizard.PRESTUDIED_KEY) is True
    for start in setup_wizard.starts():
        size_line, size_cap = setup_wizard.START_SIZES[start]
        if cap == size_cap and line in (None, size_line) and prestudied == (start == "prestudied"):
            return start
    return None


def _ahead(settings, language, line):
    """Ahead's answer: the start its values are (`ahead_start`), else Pre-studied's switch, else *N waiting*."""
    try:
        cap = _one(settings, "connect_backlog_cap", language)
    except (ValueError, TypeError, AttributeError):
        return ""
    start = ahead_start(settings, language, line)
    if start is None and value_of(settings, "connect_prestudied_only"):
        start = "prestudied"
    return S.ANSWERS["ahead"][start] if start else S.ANSWERS["ahead_cap"].format(n=cap)


# --- *Sentences from* (SOURCE-PREF): its lines, the presets, the lit one ------------------------------------------ #
SOURCE_LINES_KEY, SOURCE_SPOKEN_KEY = "logic.sentence_sources", "logic.sentence_sources_spoken"
SOURCE_LEVELS = ("more", "normal", "less")          # ▲ — ▼, in the line's order
_REAL_SPEECH = {"drama": "more", "movie": "more", "youtube": "more", "podcast": "more", "anime": "less"}
_READING = {"book": "more", "lightnovel": "more", "text": "more"}
# Each preset: its lines (only those not Normal) and its tick. Sonic's (2026-12-05): All normal · Real speech · Anime,
# and Spoken words = Real speech + the tick (Japanese only); r7 (S7): *Reading* (books, light novels, texts ▲)
SOURCE_PRESETS = {"all_normal": ({}, False), "real_speech": (_REAL_SPEECH, False), "reading": (_READING, False),
                  "anime": ({"anime": "more"}, False), "spoken": (_REAL_SPEECH, True)}


def source_kinds():
    """The lines, in their order: the library's kinds (`library_store.MEDIA_TYPES`), then *Video* (untyped)."""
    from app.sentence_score import KINDS
    return KINDS


def source_lines(held):
    """{kind: "more" | "less"} as saved: a known kind's line that isn't Normal, in the lines' order — a kind or a value
    the score doesn't know is Normal, so it is never written back (an older or hand-edited file): the score's own
    reading, `sentence_score.lines_of`."""
    from app.sentence_score import lines_of
    return lines_of(dict(held) if isinstance(held, Mapping) else None)


def source_presets(language, every=False):
    """The presets a library offers, in order: *Spoken words* in Japanese only (Chinese has no spoken words yet).
    *Reading* is the S7 tiles' (`settings_ch_sentences`): the row's older control (a page without the chapter file)
    offers the rest; `every` names it too (the lit preset, the route's answer)."""
    return [name for name in SOURCE_PRESETS if (name != "spoken" or language == "ja") and (every or name != "reading")]


def source_preset(value, language):
    """The preset whose lines and tick are `value`'s (the row's {key: …}), else "custom" — worked out, never stored, so
    the preset and the lines can't disagree. The tick counts only beside a line (with every line Normal it changes
    nothing) and only in Japanese."""
    lines = source_lines(value.get(SOURCE_LINES_KEY))
    tick = bool(lines) and language == "ja" and value.get(SOURCE_SPOKEN_KEY) is True
    for name in source_presets(language, every=True):
        if SOURCE_PRESETS[name] == (lines, tick):
            return name
    return "custom"


def source_value(preset):
    """The row's value a preset sets: every line, and the tick."""
    lines, tick = SOURCE_PRESETS[preset]
    return {SOURCE_LINES_KEY: dict(lines), SOURCE_SPOKEN_KEY: tick}


