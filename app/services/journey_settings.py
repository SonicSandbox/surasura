"""Journey v3's page settings (SPEC §1.4, J-SET; the settings table J-SET-TABLE.md and Sonic's answers, 2026-11-22):
the one place that says which settings the page has, the key each is kept in, the page's word for each value, and how
a value saved before the page reads. Settings › App › Journey (`app/qt/settings_catalog.py`), the page's ⚙ (the door's
`settings/set`, `door_route`) and its read-back (`door_state`) all go through here. Qt-free.

**The keys** (no new key while an existing one means the same, ROLES.md § The backbone): three the app already has —
*The page's theme* is `theme`, *Where each line is from* is `source_display`, *Sentences per word* is
`logic.context.max_contexts` (0 = All, `plan_rules.ALL_CONTEXTS`) — and eight new ones (`settings_manager`'s defaults).

**Meaning size** (DEF-SIZE, Sonic 2026-12-19; PROVISIONAL): `meaning_size`, how big a word's meanings are, in % of
today's size (`MEANING_SIZES`, 100 the default: nothing changes for anyone who never touches it). One key for every
place that shows a word's meaning — the journey's Meaning pane and its kanji hover, Settings' picture, and the Stats
page's word card (STATS-R2) — read through `page_value` (or `meaning_scale`, a factor); never a second key. A
hand-edited number is clamped to the steps' ends and snapped to the nearest step; anything else reads 100.

**How often it comes up** (J-WORTH, 2026-12-22): `journey_word_worth`. "ahead" (the default): ×N beside a word, its count in
this episode and the next two. "hours": beside that ×N, how often it comes up in the library, *every X h* — the level's
own rule (`word_selection.every_hours`). The left list says ×N either way. A look: the page holds the hours whatever is
chosen (`journey_render.worth_table`), so a change is applied at once.

**Meanings, until the learner chooses** (JOURNEY-FIX, Sonic 2026-12-01): *Yours, then English* once Anki Miner's
dictionaries are found (`own_dicts.chain`), else *English* — a value the learner saved is never changed
(`settings_manager` keeps no default for it, so an unsaved key reads as unchosen).

**A value saved before reads as its new meaning, never rewritten** (settings criteria 11: nothing writes on load): the
five looks read as Night, but *Modern Light* as Light; *Hidden* reads as Icon (PROVISIONAL, table Q4), *File name* and
*Icon + file name* as Icon + name. The learner's next press writes the new value. **What a press stores keeps the
YouTube preview right** — it still paints the old page from `theme` and `source_display`: Night stores *Dark Flow*,
Light *Modern Light* (the preview's own names), Icon + name *full*; *Only on hover* stores "hover", which the preview
reads as hidden (`preview.py`'s check: a value it doesn't know is "off").

The page is the journey for every look (J-RETIRE, Sonic 2026-11-23: the old page and Zen retired whole): these are
Settings' only Journey rows, and a saved *Zen Mode* reads as Night, the default — never rewritten.
"""
import math
import os
from collections.abc import Mapping

SENTENCES = "logic.context.max_contexts"
ALL = 0                         # *All* (plan_rules.ALL_CONTEXTS): every sentence the list keeps for the word
SENTENCE_CHOICES = tuple(range(1, 11)) + (ALL,)        # Settings: 1–10 or All (PROVISIONAL, table Q3); the page offers
#                                                        1 · 2 · 3 · 5 · 10 · All, all of them among these
NIGHT, LIGHT = "Dark Flow", "Modern Light"             # what Night and Light store in `theme` (the preview's names)
MEANING_SIZE = "meaning_size"
MEANING_SIZES = (90, 100, 115, 130, 150, 175, 200)   # % of today's meaning text (A− / A+ step through them; PROVISIONAL)
ACTIONS = ("known", "ignore", "pick", "pre", "line", "word", "meaning", "pitch", "filter", "focus", "lookup",
           "picker")                                   # the page's key map's actions (its ACTIONS), for your own keys

# key -> {the page's value: what is stored} for the keys whose page words differ from what they store, else the
# choices (stored as the page says them); `journey_keys` also takes your own {action: key} map
_STORED = {
    "theme": {"night": NIGHT, "light": LIGHT},
    "source_display": {"icon": "icon", "icon_name": "full", "hover": "hover"},
}
CHOICES = {
    SENTENCES: SENTENCE_CHOICES,
    "journey_pitch": ("shown", "hidden"),
    "journey_meanings": ("en", "yours_en", "yours"),
    "source_display": tuple(_STORED["source_display"]),
    "journey_word_size": ("s", "m", "l"),
    "journey_sentence_size": ("s", "m", "l"),
    "theme": tuple(_STORED["theme"]),
    "journey_keys": ("qwerty", "dvorak"),
    "journey_first_meeting": (True, False),
    "journey_focus_desk": ("keep", "hide"),             # *In Focus*: the meaning column kept or hidden (JOURNEY-FIX)
    "journey_word_worth": ("ahead", "hours"),           # *How often it comes up* (J-WORTH): ×N, or every X hours beside it
    MEANING_SIZE: MEANING_SIZES,                        # *Meaning size* (DEF-SIZE): a look, applied in the page
}
KEYS = tuple(CHOICES)           # the keys the page may set (SPEC §3.3: only §1.4's, as the table corrected them)
LOOKS = frozenset(KEYS) - {SENTENCES, "journey_meanings"}   # applied in the page: a change never re-renders

# How a value saved before the page reads (the table's §1): theme and where-from; anything else unknown is the default
_LIGHTS = (LIGHT, "modern-light")              # Light (the look's name, or the id a hand-edited file may hold); else Night
_OLD_SOURCE = {"off": "icon", "icon": "icon", "filename": "icon_name", "full": "icon_name", "hover": "hover"}


def _get(settings, key, default=None):
    node = settings
    for part in key.split("."):
        if not isinstance(node, Mapping) or part not in node:
            return default
        node = node[part]
    return node


def _default(key):
    from app import settings_manager
    return _get(settings_manager.DEFAULT_SETTINGS, key)


def page_value(settings, key):
    """`key`'s value in the page's words, as `settings` hold it now (an older value read as its new meaning)."""
    found = _get(settings, key, _default(key))
    if key == "theme":
        return "light" if found in _LIGHTS else "night"
    if key == "source_display":
        return _OLD_SOURCE.get(found, "icon") if isinstance(found, str) else "icon"     # (a hand-edited list)
    if key == SENTENCES:
        if isinstance(found, bool) or not isinstance(found, int):
            return _default(key)
        return max(ALL, found)          # a hand-edited 15 is what the run reads; below 0, All (as the run reads it)
    if key == "journey_keys" and isinstance(found, Mapping):
        return _own_keys(found)
    if key == "journey_first_meeting":
        return found if isinstance(found, bool) else _default(key)     # a hand-edited "false" is no switch
    if key == "journey_meanings" and found not in CHOICES[key]:
        return meanings_unchosen()
    if key == MEANING_SIZE:
        return _meaning_size(found)
    return found if found in CHOICES[key] else _default(key)


def _meaning_size(found):
    """A meaning size as the page reads it: a step as it is; another number clamped to the steps' ends and snapped to
    the nearest step (a hand-edited 120 reads 115, 400 reads 200); anything else (a switch, a word, NaN) the default."""
    if isinstance(found, bool) or not isinstance(found, (int, float)) or (isinstance(found, float)
                                                                          and not math.isfinite(found)):
        return _default(MEANING_SIZE)         # (an int is always finite: `isfinite` of a 400-digit one would raise)
    return min(MEANING_SIZES, key=lambda step: (abs(step - found), step))


def meaning_scale(settings):
    """*Meaning size* as a factor of today's meaning text (1.0 = 100 %): what a painted view multiplies its meaning
    font by, on top of the window's text size (the Stats page's word card, STATS-R2). Never raises."""
    try:
        return page_value(settings, MEANING_SIZE) / 100
    except Exception:
        return 1.0


def meanings_unchosen():
    """*Meanings* the learner never chose (nothing saved, or a value it doesn't offer): *Yours, then English* once
    Anki Miner's dictionaries are found — the page then says what the card will say — else *English*. One small read
    (Anki Miner's gui_config.json, a stat per dictionary): per render or read-back, never per word. Never raises."""
    try:
        from app import own_dicts
        return "yours_en" if own_dicts.chain() else "en"
    except Exception:
        return "en"


def page_values(settings):
    """{key: its value in the page's words} for every key the page has (the render's head, the door's read-back)."""
    return {key: page_value(settings, key) for key in KEYS}


LOOKUP_KINDS = ("all", "anime", "liveaction", "youtube")       # ⌕'s kinds of sentences (the page's LOOK_KINDS)


def lookup_values(settings):
    """⌕'s two (D15 kept it), as the page reads them from its head (`lookup`, `lookup_category`): Settings'
    word_search_enabled (a hand-edited "false" is no switch: shown) and word_search_category (one the page doesn't
    offer: All), as the old page read them. Rendered into the page, so both are in the render signature
    (`analyzer.compute_render_signature`'s v3 list); the page's ⚙ doesn't set them (not in KEYS)."""
    on = _get(settings, "word_search_enabled", True)
    kind = _get(settings, "word_search_category", "all")
    return {"lookup": on if isinstance(on, bool) else True,
            "lookup_category": kind if isinstance(kind, str) and kind in LOOKUP_KINDS else "all"}


def stored(key, value):
    """What setting `key` to the page's `value` stores; ValueError for a key the page doesn't have or a value it
    doesn't offer."""
    if key not in CHOICES:
        raise ValueError(f"not a journey setting: {key!r}")
    if key == "journey_keys" and isinstance(value, Mapping):
        own = _own_keys(value)
        if own != dict(value):
            raise ValueError("not a key map")
        return own
    if key == "journey_first_meeting":
        if not isinstance(value, bool):
            raise ValueError(f"not a switch: {value!r}")
        return value
    if isinstance(value, bool) or value not in CHOICES[key] or (key in (SENTENCES, MEANING_SIZE)
                                                                and not isinstance(value, int)):
        raise ValueError(f"not a choice of {key}: {value!r}")
    return _STORED.get(key, {}).get(value, value)


def stored_now(settings, key):
    """`key`'s value as stored, read the way the page reads it: what Settings shows lit (an old *Midnight* is Night)."""
    value = page_value(settings, key)
    if key == SENTENCES and value not in SENTENCE_CHOICES:
        return value                    # a hand-edited number past the choices: shown as it is, no choice lit
    return stored(key, value)


def _own_keys(value):
    """Your own key map, the part of it that is one: known actions, each a key of a few characters (or "" for none)."""
    return {action: key for action, key in value.items()
            if action in ACTIONS and isinstance(key, str) and len(key) <= 12 and "\n" not in key}


# --- the door (SPEC §3.3: `settings/set` {key, value}; `state`'s "settings") -------------------------------------- #
def door_route(body, app):
    """The page's ⚙: `{key, value, at?}` -> `{saved: the value in the page's words}`. Only the page's keys, only the
    values it offers; written through the window's settings service (the learner's press: one key, one write), or
    without a window onto the file as it is (`save_keys`; a `logic.` key put in its place, the block kept).

    A setting is the learner's last press. settings.json has one change time for every key, so a press that waited
    (`at`) is stale only when the file was written since and the setting is no longer what the page showed before the
    press (`was`): changed in Settings meanwhile, it stays. The page itself lets go of one older than a day."""
    from app import door
    from app.services import journey_door
    from app.services.settings import put
    key, value, was = body.get("key"), body.get("value"), body.get("was")
    try:
        to_store = stored(key, value)
    except (ValueError, TypeError):
        raise door.RouteError("Surasura couldn't read that setting.", "refused")
    service = getattr(getattr(app, "services", None), "settings", None)
    if was is not None and journey_door.stale(body.get("at"), _changed_ns()):
        now = page_value(_saved(app), key)
        if now != was and now != value:
            raise door.RouteError("This setting was changed in Surasura since: it stays.", journey_door.STALE)
    if service is not None:
        service.set({key: to_store})
    else:
        from app import settings_manager
        settings_manager.save_keys(update=lambda on_file: put(on_file, key, to_store))
    return {"saved": page_value(_nested(key, to_store), key)}


def door_state(lang, since_ns, app):
    """`state`'s "settings": every page setting in the page's words when settings.json changed since the page's
    render (`since_ns`; None: always), else None (left out)."""
    changed = _changed_ns()
    if since_ns is not None and changed is not None and changed <= since_ns:
        return None
    settings = _saved(app)
    from app.journey_render import known_score, study_order
    return {**page_values(settings), "known_score": known_score(settings),     # COMPREHENSION-1: Settings' row
            "study_order": study_order(settings)}                             # JOURNEY-STUDY-ORDER: the order it opens on


def _saved(app):
    """The settings now: the window's service, or without a window the file's."""
    service = getattr(getattr(app, "services", None), "settings", None)
    if service is not None:
        return service.get()
    from app import settings_manager
    return settings_manager.load_settings()


def _changed_ns():
    """settings.json's last change (ns), or None when there is none yet."""
    from app.path_utils import get_settings_path
    try:
        return os.stat(get_settings_path()).st_mtime_ns
    except OSError:
        return None


def _nested(key, value):
    """{key: value} as settings.json holds it (a dotted `logic.` path nested)."""
    out = value
    for part in reversed(key.split(".")):
        out = {part: out}
    return out
