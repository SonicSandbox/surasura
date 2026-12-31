"""The setup wizard's services (W3.5 part 3; the signed draft `wizard-draft/WIZARD-DRAFT.md`, WZ-1…WZ-7), Qt-free: what
each of the six pages starts with, what it writes on *Next*, and the reads and jobs behind it. The Qt pages
(`app/qt/wizard.py`) only paint the answers.

- **The pages** (`PAGES`): your language · what you know · your shows (and covers) · card order (and the "may Surasura
  keep them in order" consent, HY-9) · cards made for you · your list (the level, then Generate). Then, while D1's
  first-cards line waits for a yes (`start_offered`), ONB-1's *Your start* (`START`): *Try it small · Full start ·
  Pre-studied only*, its *Start* the yes (`save(START)` on the window's thread, then `start_cards` on a worker).
- **What a page writes** (`writes`, pure): exactly its keys, on *Next*, one `set` call (`save`) — nothing earlier;
  *Skip* calls nothing, so it writes nothing. `finish` writes `onboarding_completed` (Generate, or *Skip* on the last
  page; never *Finish later*). Never `logic.automation` (D29's one switch also covers the automatic sync and Generate;
  its default is on).
- **Where a page starts** (`preselect`): a profile that never finished setup gets the draft's preselects (the
  recommended choices); *Set up again* (`onboarding_completed` True) gets what the settings say now.
- **Upgrading from 2.x** (`upgrading`; Sonic's WZ-8 / P4.1-3 answer, 2026-10-15): set up in 2.x (`onboarding_completed`
  True) but never shown 3.0's pages (`setup_seen` empty), the whole wizard opens once. Each page shows what the 2.x
  settings hold; a choice 2.x never had (covers, keeping cards in order, cards made for you) starts at the recommended
  one, as for a new user. Any close records the pages seen (`seen`), *Skip* and *Finish later* writing nothing else.
  `setup_seen` holds the version whose pages were seen (`SETUP_VERSION`), so a later version can show its new ones.
- **The reads** (`anki_look`, `library_rows`, `level_numbers`) are a worker's: Anki through the Anki window's own reads
  (`app/anki_window.py`), the library through a read-only handle of the store, the level through the Rarity slider's
  recipe (`token_index.preview_frequencies`, `word_selection.band_previews`, D13's `auto_band`).
- **The job** (`first_sync`) goes through the registry: the first known-words sync is the Anki window's `anki-sync`
  job (the user's own first sync — `anki_sync.may_sync`'s "never-synced" gate — the wizard's *Next* is that act;
  append-only; refused while an update holds Surasura's children). Content comes in through the window's own *+ Add*
  (W3.2): setup never starts the 2.x Content Manager.
- **The folders your shows and books are in** (SRC W1a; RUNBOOK §1b S1 + D1): page 3's picks are checked by the store's
  own rule (`folder_refused`), then on *Next* added and given setup's first look (`read_folders`: `Store.add_source`,
  `sources.scan(first=library_store.SORT)` — New arrivals, quietly, for setup's sort screen; Mado-O, Sonic 2026-10-30),
  a worker's; what the sorting put in the mine line offers *Needs you*'s one line (`sorted_offer`), *Make
  cards for your first 20 episodes?*, whose *Make cards* logs them as entering the mine line by the user's choice
  (`first_cards`, after Connect's switch is on). *Skip a folder…* (K6): a folder inside the picked ones checked by the
  store's rule (`skip_refused`), skipped on *Next* before its folder's first look (`read_folders(skips=)`).

Nothing here waits on the caller's thread except the calls named as a worker's.
"""
import os
import time

PAGES = ("language", "known", "shows", "order", "cards", "level")
LATER = ("leave", "mark", "aside")
LANGUAGES = ("ja", "zh")
KNOWN_HOW = ("anki", "import", "fresh")

# WZ-3: the three-way choice for cards of words not on your list -> (junban_later_tag, _flag, _suspend).
LATER_FLAGS = {"leave": (False, False, False), "mark": (True, True, False), "aside": (True, False, True)}
LISTED_TIERS = ("now", "soon", "goal", "arrivals")    # page 3's rows: what is in the library (never the graduated)
SEEN = "setup_seen"             # the version whose setup pages the learner has seen ("" never: a 2.x profile)
SETUP_VERSION = "3.0"           # this version's pages (3.1 may show only the pages added since: the follow-up list)
PASSED = "setup_passed"         # the pages a profile that never finished saved with *Next* (shown as saved next time)
BIG_LIBRARY = 15000             # K5 (Sonic 2026-10-25): setup's first look warns once it has found this many items
BUSY_WAIT_S = 0.5               # K4: a busy library (another save, another look) is asked again this often while page
                                # 3 waits — never given up on (*Stop* ends the wait)


# --- opening ---------------------------------------------------------------------------------------------------- #
def should_open(settings):
    """The wizard opens while setup was never finished (`onboarding_completed` not True), and once for a profile set
    up in 2.x that never saw these pages (`upgrading`)."""
    return (settings or {}).get("onboarding_completed") is not True or upgrading(settings)


def _new(settings):
    """A profile that never finished setup: every page's preselect is the recommended one, and *Next* writes it all."""
    return (settings or {}).get("onboarding_completed") is not True


def upgrading(settings):
    """Set up in 2.x (`onboarding_completed` True: 2.x's first run, brought over by the import) and never shown this
    version's pages (`setup_seen` empty)."""
    settings = settings or {}
    return settings.get("onboarding_completed") is True and not str(settings.get(SEEN) or "").strip()


def _language(language):
    language = str(language or "").strip().lower()
    if language not in LANGUAGES:
        raise ValueError(f"not a language: {language!r}")
    return language


def _later_of(settings):
    """The three-way choice Junban's switch reads as (Kyou-MO: `junban_off_list`, `unlisted.choice` — 3.0.17's keys
    while it is unset): *Set aside* with its suspend → *Set them aside*, without → *Mark them*; *Leave* or *At the
    back* → *Leave them* (the nearest)."""
    try:
        from modules.junban import unlisted
    except Exception:
        return "leave"
    opts = unlisted.options(settings)
    if not opts["tag"]:
        return "leave"
    return "aside" if opts["suspend"] else "mark"


def _pair(settings):
    """The recorded pair's language ("" when no deck is recorded): 順's switch was turned on for that language."""
    from app import replan_preview
    if not str(settings.get(replan_preview.DECK) or "").strip():
        return ""
    return str(settings.get(replan_preview.LANGUAGE) or "").strip().lower() or "?"


def preselect(settings, language):
    """Every page's starting answers -> {page: answers} (the answers' shapes are `writes`'). A profile that never
    finished setup: the draft's preselects (From Anki, covers on, kept in order, *Leave them*, cards made, Automatic);
    *Set up again*: what the settings say now; a profile brought over from 2.x (`upgrading`): what its settings say,
    and the recommended choice where 2.x never asked (covers on, kept in order, cards made) — without saved decks,
    *What you know* keeps what came over (`fresh`: nothing more brought in). The language, the saved decks and 順's deck
    are always the settings' — never 順's deck while it is the one recorded for the other language (one `junban_deck`
    for both: AD-1)."""
    settings = settings or {}
    language = language if language in LANGUAGES else "ja"
    decks, deck, band = _reads(settings, language)
    if _new(settings):
        draft = {"language": {"language": language},
                 "known": {"how": "anki", "decks": decks},
                 "shows": {"covers": True},
                 "order": {"keep_in_order": True, "deck": deck, "later": "leave"},
                 "cards": {"make_cards": True, "open_anki": False},
                 "level": {"automatic": True, "band": band}}
        passed = [p for p in PAGES if p in (settings.get(PASSED) or [])]
        if passed:                  # *Finish later*, then back: a page already saved shows what it saved (IK2-2)
            now = _current(settings, language, decks, deck, band)
            draft.update({p: now[p] for p in passed})
        return draft
    out = _current(settings, language, decks, deck, band)
    if upgrading(settings):         # brought over from 2.x: what 2.x never asked starts at the recommended choice
        out["shows"]["covers"] = True
        out["order"]["keep_in_order"] = True
        out["cards"]["make_cards"] = True
    return out


def keeps_order(settings, how, shown):
    """*Card order*'s *keep them in order* switch while the learner hasn't touched it, for page 2's way `how` -> on /
    off: off after *Start fresh* on a profile that never finished setup (Fresh-U row 2: a fresh start never moves the
    cards of a deck already there — the learner turns it on); else `shown`, the page's own preselect."""
    if how == "fresh" and _new(settings):
        return False
    return bool(shown)


def new_cards(settings, deck):
    """(A worker; *Card order*.) How many new cards `deck` holds — the cards *keep them in order* moves (順's own
    query: unsuspended, never one in a filtered deck) — or None (no deck, 順 not in this Surasura, Anki not answering).
    Reads Anki only. Never raises."""
    if not deck:
        return None
    try:
        from app import anki_connect
        from modules.junban.ankiconnect import new_card_query
        return len(anki_connect.find_cards(anki_connect.address(settings or {}), new_card_query(deck)))
    except Exception:
        return None


def junban_deck(settings, language):
    """順's deck for `language`, or None — None while it is the deck recorded for the other language (AD-1)."""
    from app import replan_preview
    deck = str(settings.get("junban_deck") or "").strip() or None
    if _pair(settings) not in ("", language) and deck == str(settings.get(replan_preview.DECK) or "").strip():
        deck = None
    return deck


def backlog_shows(language, settings, deck):
    """(A worker; setup's *Card order*, Michi-C A7B-3.) The shows behind `deck`'s new cards ->
    `modules/junban/backlog_shows`' offer record, or None (順 not in this Surasura, Anki closed, no Anki Miner card).
    Reads Anki only; worked out again from the library each time (page 3's reading may have taken shows in)."""
    try:
        from modules.junban import backlog_shows as shows
    except Exception:
        return None
    return shows.refresh(language, settings, force=True, deck=deck)


def _reads(settings, language):
    """(this language's saved decks, 順's deck — None while it is the other language's recorded one —, the band)."""
    from app import anki_window
    decks = anki_window.saved(settings, language)[0]
    return decks, junban_deck(settings, language), ((settings.get("logic") or {}).get("selection") or {}).get("band")


def kept_in_order(settings, language):
    """Does 順 keep `language`'s cards in order by itself: the consent given (`junban_auto_actions`) and recorded for
    this language — though 順's deck moved since (AD-2: the host stands aside until the pair is recorded again; a *Next*
    never revokes the yes). The one rule *Card order* reads back and Settings' Your setup says (Fresh-U row 2)."""
    settings = settings or {}
    return settings.get("junban_auto_actions") is True and _pair(settings) == language


def _current(settings, language, decks, deck, band):
    """What the settings say now, as every page's answers (*Set up again*; what *Card order*'s *Next* compares with)."""
    kept = kept_in_order(settings, language)
    auto =((settings.get("logic") or {}).get("selection") or {}).get("auto") is True
    return {"language": {"language": language},
            "known": {"how": "anki" if decks else "fresh", "decks": decks},
            "shows": {"covers": settings.get("covers_download") is True},
            "order": {"keep_in_order": kept, "deck": deck, "later": _later_of(settings)},
            "cards": {"make_cards": settings.get("connect_enabled") is True,
                      "open_anki": settings.get("connect_open_anki") is True},
            "level": {"automatic": auto, "band": band}}


# --- writing ---------------------------------------------------------------------------------------------------- #
def writes(page, answers, settings, language):
    """Pure: exactly the keys `page` writes on *Next* for `answers` -> {key: value} (top-level names, dotted `logic.…`
    paths), `settings` the settings now (for the merges), `language` the wizard's language. {} when the page has
    nothing to write (Start fresh, Import a list — the importer writes its own —, From Anki with no deck, the cards
    switch absent: `make_cards` None)."""
    from app import replan_preview
    answers = answers or {}
    settings = settings or {}
    if page == "language":
        return {"target_language": _language(answers.get("language"))}
    language = _language(language)
    if page == "known":
        how = answers.get("how")
        if how not in KNOWN_HOW:
            raise ValueError(f"not a way to know words: {how!r}")
        decks = [str(d) for d in (answers.get("decks") or []) if str(d).strip()]
        if how != "anki" or not decks:
            return {}
        per_language = {k: list(v) for k, v in dict(settings.get("anki_sync_decks") or {}).items()}
        per_language[language] = decks          # this language's entry; another language's kept (`anki_window.merge`)
        out = {"anki_sync_decks": per_language}
        # The page's "stays in sync" (IK): the automatic known-words sync is gated on `anki_sync_auto`, off by default —
        # turned on by a new profile's From Anki, or by a way or decks the learner changed; an untouched page on *Set up
        # again* or an upgrade keeps the setting as it is (R2-2: 2.x's own *Keep in sync*).
        was = None if _new(settings) else _current(settings, language, *_reads(settings, language))["known"]
        if was is None or was["how"] != "anki" or list(was["decks"]) != decks:
            out["anki_sync_auto"] = True
            # FRICTION-SETTINGS (C3): with it the Generate after new known words — the keeper never hears of a sync,
            # so without it a card marked known in Anki left the list and levels as they were until a press
            out["anki_auto_generate"] = True
        return out
    if page == "shows":
        return {"covers_download": bool(answers.get("covers"))}
    if page == "order":
        later = answers.get("later", "leave")
        if later not in LATER:
            raise ValueError(f"not a choice for cards not on your list: {later!r}")
        tag, flag, suspend = LATER_FLAGS[later]
        deck = str(answers.get("deck") or "").strip()
        keep = bool(answers.get("keep_in_order"))
        kept = keep and bool(deck)
        # *Set up again* writes only what the user changed on the page (AD-1…3): a choice shown as it was — a mix of
        # later actions shown as its nearest, a consent given for the other language — is never written over.
        was = None if _new(settings) else _was_order(settings, language)
        out = {}
        if was is None or keep != was["keep_in_order"] or deck != (was["deck"] or ""):
            if kept:
                out.update({"junban_auto_actions": True, replan_preview.DECK: deck, replan_preview.LANGUAGE: language,
                            "junban_deck": deck})
            elif _pair(settings) in ("", language):   # never the other language's consent, pair or 順's deck
                out.update({"junban_auto_actions": keep, replan_preview.DECK: "", replan_preview.LANGUAGE: ""})
                if deck:
                    out["junban_deck"] = deck
        if was is None or later != was["later"]:
            out.update({"junban_later_tag": tag, "junban_later_flag": flag, "junban_later_suspend": suspend,
                        "junban_off_list": "aside" if tag else "leave"})        # Kyou-MO: the one switch
        return out
    if page == "cards":
        if answers.get("make_cards") is None:
            return {}
        out = {"connect_enabled": bool(answers.get("make_cards"))}
        open_anki = answers.get("open_anki")
        # Connect's: only with *Make cards* on (alpha 3 IK-4); *Set up again* writes it only when it changed (AD-1…3)
        if answers.get("make_cards") and open_anki is not None and (
                _new(settings) or bool(open_anki) != (settings.get("connect_open_anki") is True)):
            out["connect_open_anki"] = bool(open_anki)
        return out
    if page == START:
        return _start_writes(answers, settings, language)
    if page == "level":
        if answers.get("automatic"):
            return {"logic.selection.auto": True}
        out = {"logic.selection.auto": False}
        if answers.get("band"):
            out["logic.selection.band"] = str(answers["band"])
        return out
    raise ValueError(f"not a page: {page!r}")


def _was_order(settings, language):
    """*Card order* as the settings say now (never the upgrade's recommended consent: it is written once chosen)."""
    return _current(settings, language, *_reads(settings, language))["order"]


def _decks_update(language, decks):
    """The settings service's `update` for the known page: `language`'s decks written onto the file's own
    `anki_sync_decks` as it is when written — another language's entry, and another program's save meanwhile, kept
    (`anki_window.merge`'s rule, for the decks alone: the wizard never writes `anki_sync_fields`)."""
    decks = [str(d) for d in decks]

    def update(settings):
        per_language = dict(settings.get("anki_sync_decks") or {})
        per_language[language] = list(decks)
        settings["anki_sync_decks"] = per_language
    return update


def save(settings_service, page, answers, language):
    """*Next* on `page`: its keys (`writes`, merged onto the settings now) in one `set` call -> the dict written.
    The known page's decks go as an `update=` (AD-4): merged onto the file as it is when written, never the window's
    copy. Safe on a window's thread (`set` queues)."""
    from app.services.settings import thaw
    settings = thaw(settings_service.get())
    changes = writes(page, answers, settings, language)
    mark = _passed(settings, page) if changes else {}
    if page == "known" and changes:
        language = _language(language)
        settings_service.set(dict({k: v for k, v in changes.items() if k != "anki_sync_decks"}, **mark),
                             update=_decks_update(language, changes["anki_sync_decks"][language]),
                             keys=("anki_sync_decks",))     # heard: the Decks row, the backlog's read (#SYQF6C)
    elif page == START and "connect_backlog_cap" in changes:       # ONB-1: this language's cap, merged at write time
        cap = START_SIZES[answers["start"]][1]
        settings_service.set(dict({k: v for k, v in changes.items() if k != "connect_backlog_cap"}, **mark),
                             update=_cap_update(_language(language), cap), keys=("connect_backlog_cap",))
    elif changes:
        settings_service.set(dict(changes, **mark))
    return changes


def _passed(settings, page):
    """A profile that never finished setup: `page` among the pages saved with *Next* (`PASSED`, in page order), so
    *Finish later* and back shows what was saved, never the recommended choice over it -> {} once setup finished."""
    if not _new(settings):
        return {}
    had = settings.get(PASSED) or []
    return {PASSED: [p for p in PAGES if p in had or p == page]}


def reopen_at(settings):
    """ONB-2 (closed mid-setup, setup opens at the step it was on): a profile that never finished setup -> the furthest
    page it saved with *Next* (`PASSED`) — the wizard opens on the step after it — or None (none yet, or finished)."""
    if not _new(settings):
        return None
    had = (settings or {}).get(PASSED) or []
    return next((p for p in reversed(PAGES) if p in had), None)


def finish(settings_service):
    """Setup done (Generate pressed, or *Skip* on the last page): `onboarding_completed`, and this version's pages seen
    -> the dict written."""
    changes = {"onboarding_completed": True, SEEN: SETUP_VERSION}
    settings_service.set(changes)
    return changes


def seen(settings_service):
    """A 2.x profile's wizard closed (*Finish later*, or the window's quit): this version's pages seen, so it opens
    once — nothing else written (`onboarding_completed` is already True) -> the dict written."""
    changes = {SEEN: SETUP_VERSION}
    settings_service.set(changes)
    return changes


# --- the reads (a worker's) ----------------------------------------------------------------------------------- #
SAMPLE = 20                     # notes read per preselected deck to tell its language (Backfill's kana rule)


def _studied(url, names, suspended):
    """{deck: [its studied note ids]} in ONE request — `anki_sync.deck_study_counts`' query, the ids kept so the
    language can be read from them (a failed slot is no notes). Raises AnkiError."""
    from app import anki_connect, anki_sync
    replies = anki_connect.multi([{"action": "findNotes", "params": {"query": anki_sync.scope_query([d], suspended)}}
                                  for d in names], url)
    out = {}
    for deck, reply in zip(names, list(replies) + [None] * (len(names) - len(replies))):
        result = reply.get("result") if isinstance(reply, dict) and reply.get("error") is None else None
        out[deck] = result if isinstance(result, list) else []
    return out


def _reads_as(notes):
    """A deck's language from its notes: "ja" when more than half hold kana in a field (Backfill's rule,
    `modules/junban/backfill.note_language`: every real Japanese note type does), "zh" when more than half hold Han
    and it isn't Japanese, else None (another language, or nothing to read)."""
    import re
    from app.unicode_ranges import HAN, KANA_LETTERS
    kana_re, han_re = re.compile(f"[{KANA_LETTERS}]"), re.compile(f"[{HAN}]")
    texts = [" ".join(str(f.get("value") if isinstance(f, dict) else f or "") for f in (n.get("fields") or {}).values())
             for n in notes if isinstance(n, dict)]
    if not texts:
        return None
    if sum(1 for t in texts if kana_re.search(t)) * 2 > len(texts):
        return "ja"
    return "zh" if sum(1 for t in texts if han_re.search(t)) * 2 > len(texts) else None


def anki_look(settings, language):
    """(A worker.) Is Anki open, and which decks has it -> {"open", "say" (None, or what Anki said that the user can
    act on, as written: a permission prompt, an add-on to update), "running" (Anki didn't answer: an Anki process is
    running — AnkiConnect missing — True, none False, can't tell None; §C11), "decks" [(name, studied cards)],
    "preselected" [names]} — the saved decks, else the Anki window's first-open pick (every deck with studied cards, largest first:
    `anki_window.preselect`) of the decks that read as this language (the draft; AD-5: a Japanese deck is never
    preselected for Chinese). One read: every deck counted once, a few notes of the picked ones (AD-10). Never raises."""
    from app import anki_connect, anki_window
    settings = settings or {}
    saved, _fields, suspended = anki_window.saved(settings, language)
    url = anki_connect.address(settings)
    report = anki_connect.probe(url)
    if report.get("ok"):
        try:
            names = anki_connect.deck_names(url)
            studied = _studied(url, names, suspended)
            picked = list(saved)
            if not picked:
                picked = anki_window.preselect({deck: len(ids) for deck, ids in studied.items()})
                sample = {deck: list(studied[deck][:SAMPLE]) for deck in picked}
                wanted = sorted({i for ids in sample.values() for i in ids})
                by_id = {n.get("noteId"): n for n in anki_connect.notes_info(url, wanted) if isinstance(n, dict)}
                picked = [deck for deck in picked
                          if _reads_as([by_id.get(i) for i in sample[deck]]) == language]
            decks = [(name, len(studied.get(name) or ())) for name in names]
            return {"open": True, "say": None, "decks": decks, "preselected": picked}
        except anki_connect.AnkiError as e:
            report = {"ok": False, "error": f"Anki stopped answering: {e}"}       # `read_probe`'s report
    state, said = anki_window.connection(report)
    look = {"open": False, "say": said if state == "problem" else None, "decks": [], "preselected": []}
    if state == "closed" and not report.get("timed_out"):
        look["running"] = _anki_running()           # §C11: open without AnkiConnect, or closed
    return look


def _anki_running():
    """(A worker.) Is an Anki running though AnkiConnect didn't answer (§C11)? The one look Settings' row takes too
    (`ankiconnect_addon.running`: the process list): True / False, or None when it can't tell."""
    from app import ankiconnect_addon
    return ankiconnect_addon.running()


def library_rows(settings, language):
    """(A worker.) What is in the library now, one row per title (a show, a book) -> [{"name", "count" (its files),
    "folder" (where its first file is), "ours" (that folder is in Surasura's own data folder), "kind" (W3.2 Q3:
    "shows" · "reading" · "videos" by the title's media type or the store's guess, as the rows' stones read it; None
    for files no title holds)}] in the library's order (NOW, Soon, 6+ Months, New arrivals); [] for an empty
    library or no store. A read-only look: the store is never built or migrated here."""
    from app import library_store
    from app.path_utils import get_data_path, get_user_files_path
    data_dir = get_data_path(language)
    try:
        store = library_store.open_store(language, data_dir, get_user_files_path(language), role="reader")
    except Exception as e:
        print(f"Setup: the library couldn't be read ({e})")
        return []
    if store is None:
        return []
    try:
        roots = {rid: path for rid, path in store.conn.execute("SELECT id, path FROM roots")}
        rank = " ".join(f"WHEN '{t}' THEN {n}" for n, t in enumerate(LISTED_TIERS))
        rows = store.conn.execute(
            "SELECT i.work_id, w.title, i.rel_path, i.root_id, w.media_type FROM items i "
            "LEFT JOIN works w ON w.id = i.work_id "
            f"WHERE i.tier IN ({', '.join('?' * len(LISTED_TIERS))}) ORDER BY CASE i.tier {rank} END, i.ord, i.id",
            LISTED_TIERS).fetchall()
        guessed = {w: store.media_type(w)[0] for w in {r[0] for r in rows if r[0] is not None and r[4] is None}}
    except Exception as e:
        print(f"Setup: the library couldn't be read ({e})")
        return []
    finally:
        store.close()
    from app.services.stone_plan import _KIND             # --- W3.2 Q3: a title's kind, as its row's stones read it
    titles = {}
    own = os.path.normcase(os.path.normpath(data_dir))
    for work_id, title, rel, root_id, media_type in rows:
        folder_rel = rel.rsplit("/", 1)[0] if "/" in rel else ""
        key = ("work", work_id) if work_id is not None else ("folder", root_id, folder_rel)
        row = titles.get(key)
        if row is None:
            base = roots.get(root_id) or data_dir
            name = title or (folder_rel.rsplit("/", 1)[-1] if "/" in folder_rel else "") or rel.rsplit("/", 1)[-1]
            folder = os.path.normpath(os.path.join(base, *folder_rel.split("/")))
            # Hon-SM: a title's type as the store guesses it when nobody said (a .txt reads as a book, never
            # "1 episode"); `ours`: its copy is in Surasura's own data folder, whose tier folders (2.x's names) the
            # row never shows
            media = media_type if media_type is not None else guessed.get(work_id)
            titles[key] = row = {"name": name, "count": 0, "folder": folder,
                                 "ours": (os.path.normcase(folder) + os.sep).startswith(own + os.sep),
                                 "kind": _KIND.get(media, "shows") if work_id is not None else None}
        row["count"] += 1
    return list(titles.values())


def add_samples(language):
    """(A worker; W3.2 Q3.) *Try it with samples first*: the bundled samples copied into the tier folders that are still
    empty (`path_utils.seed_samples`, the Content Manager's own), then those folders synced into the store, as the
    Content Manager synced them (`sync_for_window`) -> how many were copied (0: the library has files)."""
    from app import library_store
    from app.path_utils import get_data_path, get_user_files_path, seed_samples
    language = _language(language)
    n = seed_samples(language)
    if n:
        try:
            store = library_store.open_store(language, get_data_path(language), get_user_files_path(language),
                                             role="window")
            if store is not None:
                with store:
                    library_store.sync_for_window(store, [library_store.FOLDER_OF_TIER[t]
                                                          for t in library_store.ANALYSED])
        except Exception as e:
            print(f"Setup: the samples' folders couldn't be synced now ({e}); the next sync takes them in")
    return n


def _window_store(language, role="window"):
    from app import library_store
    from app.path_utils import get_data_path, get_user_files_path
    return library_store.open_store(language, get_data_path(language), get_user_files_path(language), role=role)


def folder_refused(language, path):
    """(A worker; SRC W1a.) Why page 3 can't read `path` as a folder of shows and books — the store's own rule (B3,
    `NotASource`'s plain words: Surasura's own folders, a whole drive, the user folder, not a folder) — or None. No
    library yet: None (going on says so). Nothing is written."""
    store = _window_store(_language(language), role="reader")
    if store is None:
        return None
    try:
        return store._not_a_source(path)
    finally:
        store.close()


def skip_refused(language, path, chosen=()):
    """(A worker; K6.) Why page 3 can't skip `path` (*Skip a folder…*) — the store's own rule
    (`library_store.skip_refusal`'s plain words) over the folders already read and the ones `chosen` on the page — or
    None. No library yet: the chosen folders alone. Nothing is written."""
    from app import library_store
    sources, skipped = [(None, p) for p in chosen or ()], []
    store = _window_store(_language(language), role="reader")
    if store is not None:
        try:
            sources += store._read_sources()
            skipped = [f["key"] for f in store.skipped_folders()]
        finally:
            store.close()
    return library_store.skip_refusal(path, sources, skipped)[0]


class _Waiting(Exception):
    """(Inside `read_folders`.) Another look is reading the library: wait for it, as for a busy store."""


def _patient(call, stop, waiting):
    """K4 (alpha 4, Mattias's note 5: page 3 said "couldn't be read: the library is busy" and gave up): `call()`, asked
    again every BUSY_WAIT_S while the library is busy — another window's or program's save (`StoreBusy`), or another
    look reading it — with `waiting(True)` once it has to wait and `waiting(False)` when it goes on. -> `call()`'s
    answer, or `_STOPPED` when *Stop* was pressed while it waited (a look keeps what it took in before)."""
    from app import library_store
    told = False
    try:
        while True:
            try:
                return call()
            except (library_store.StoreBusy, _Waiting):
                pass
            if stop is not None and stop():
                return _STOPPED
            if not told and waiting is not None:
                waiting(True)
                told = True
            time.sleep(BUSY_WAIT_S)
    finally:
        if told and waiting is not None:
            waiting(False)


_STOPPED = object()


def read_folders(language, paths, progress=None, stop=None, skips=(), waiting=None, copying=None):
    """(A worker; SRC W1a.) *Next* on page 3 with folders picked: each one added (`Store.add_source`) and given its first
    look (`sources.scan(first=library_store.SORT)`: SRC-1 as Mado-O changed it — New arrivals, by show, quietly,
    waiting for setup's sort screen: no card is made for them by itself, S1; a 2.x NOW / Soon folder still Current) ->
    {"ready", "found", "shows", "added", "stopped", "busy", "read" [path], "refused" [(path, why)], "unreachable"
    [path], "failed" [(path, why)], "offered", "ids" [the items it took in], "came" (files, titles) those are
    (`_came_in`), "skipped" / "short" / "waiting" (why a file found didn't come in, where the look says)}. `read`: the
    folders this call dealt with
    (taken in, refused, unreachable, failed); the others — after a Stop, or a look already running — weren't looked at, to read later.
    `progress(found, shows)`: every folder's so far; `stop()` is asked between files — a stopped look keeps what it
    took in. `skips` (K6, *Skip a folder…*): folders inside them never read — each skipped (`Store.skip_folder`) as soon
    as the folder holding it is added, before its look; one no folder read holds is refused (`refused`, its reason).
    K4: a busy library — another save, another look — is waited for (`waiting(True)` / `waiting(False)`,
    page 3's *Waiting for your library…*) and the read goes on by itself; *Stop* ends the wait (`stopped`; the folder
    not reached stays listed). `busy` stays False (kept for an older caller). K5: `copying(done, total)` while a
    folder's new files are copied in (`sources.scan`'s, that folder's); page 3 warns once `found` reaches BIG_LIBRARY.
    `ready` False: no library yet (nothing done). Episodes taken into the mine line (only a 2.x NOW / Soon folder's
    now: the rest wait in New arrivals) → the one *Needs you* line, *Make cards for your first 20 episodes?* (D1);
    none there → no line here — the sort screen's end asks again (`sorted_offer`)."""
    from app import library_store, sources
    language = _language(language)
    out = {"ready": True, "found": 0, "shows": 0, "added": 0, "stopped": False, "busy": False, "read": [],
           "refused": [], "unreachable": [], "failed": [], "offered": False, "skipped": 0, "short": 0, "waiting": 0}
    store = _window_store(language)
    if store is None:
        return dict(out, ready=False)
    taken, pending = [], list(skips or ())
    with store:
        for path in paths:
            if stop is not None and stop():
                out["stopped"] = True
                break
            try:
                root = _patient(lambda path=path: store.add_source(path), stop, waiting)
            except library_store.NotASource as e:
                out["refused"].append((path, e.reason))
                out["read"].append(path)
                continue
            except Exception as e:                       # a damaged store: this folder's, never the others'
                out["failed"].append((path, str(e)))
                out["read"].append(path)
                continue
            if root is _STOPPED:
                out["stopped"] = True
                break
            halted = False
            for skip in list(pending):                   # K6: before its look, so nothing of it is ever read
                try:
                    if _patient(lambda skip=skip: store.skip_folder(skip), stop, waiting) is _STOPPED:
                        halted = True                    # stopped before its skip: its look never runs (unread)
                        break
                    pending.remove(skip)
                except library_store.NotASource:
                    pass                                 # (inside a folder added later, perhaps)
                except Exception as e:
                    out["failed"].append((skip, str(e)))
                    pending.remove(skip)
            if halted:
                out["stopped"] = True
                break
            before = (out["found"], out["shows"])

            def told(found, shows, before=before):
                if progress is not None:
                    progress(before[0] + found, before[1] + shows)
            def look(root=root, told=told):
                got = sources.scan(store, language, root, first=library_store.SORT, progress=told, stop=stop,
                                   copying=copying)
                if got.get("busy"):
                    raise _Waiting()                     # another look is reading: wait for it, then look
                return got
            try:
                got = _patient(look, stop, waiting)     # a busy store mid-look: what came in is kept, the look goes on
            except Exception as e:                       # one folder's failure never ends the others' looks
                out["failed"].append((path, str(e)))
                out["read"].append(path)
                continue
            if got is _STOPPED:
                out["stopped"] = True
                break
            out["read"].append(path)
            if not got.get("reachable", True):
                out["unreachable"].append(path)
                continue
            for key in ("found", "shows", "added", "skipped", "short", "waiting"):
                out[key] += int(got.get(key) or 0)
            taken += list(got.get("ids") or ())
            if got.get("stopped"):
                out["stopped"] = True
                break
        if not (out["stopped"] or out["busy"]):
            out["refused"] += [(s, store.skip_refused(s) or library_store.SKIP_OUTSIDE) for s in pending]
        out["ids"] = taken
        out["came"] = _came_in(store, taken)
        in_line = _in_line(store, taken)
    if in_line:
        out["offered"] = _offer_cards(language)
    return out


def _came_in(store, ids):
    """(files, titles) the items `ids` are, counted as a look counts what it finds: a book's parts are its one file."""
    from app import library_store
    from app.path_utils import BOOK_EXTENSIONS
    files, titles = set(), set()
    for part in library_store._chunks(list(ids), 500):
        for item_id, work_id, key in store.conn.execute(
                "SELECT i.id, i.work_id, MIN(p.content_key) FROM items i LEFT JOIN pairings p ON p.item_id = i.id "
                "AND p.content_key >= 'src:' AND p.content_key < 'src;' "
                f"WHERE i.id IN ({','.join('?' * len(part))}) GROUP BY i.id", part):
            book, _, n = (key or "").rpartition("#")
            files.add(book if n.isdigit() and book.lower().endswith(BOOK_EXTENSIONS) else item_id)
            titles.add(("item", item_id) if work_id is None else work_id)
    return len(files), len(titles)


def _in_line(store, ids):
    """Whether any of `ids` is in the mine line (D1)."""
    from app.connect import library
    try:
        return bool(set(ids) & set(library.mine_line(store))) if ids else False
    except Exception as e:
        print(f"Setup: the mine line couldn't be read ({e})")
        return False


def _offer_cards(language):
    from app.services import needs
    try:
        needs.offer(language, needs.FIRST_CARDS)
        return True
    except Exception as e:                               # the seen file held or newer: the line isn't offered
        print(f"Setup: the cards line couldn't be offered ({e})")
        return False


def sorted_offer(language, ids):
    """(A worker; Mado-O.) The sort screen ended: D1's *Make cards for your first 20 episodes?* line, offered when what
    setup's scan took in (`ids`, `read_folders`' "ids") reached the mine line through the learner's sorting — the same
    check `read_folders` makes (its scan lands in New arrivals now, so nothing is in the line there). -> offered."""
    store = _window_store(language)
    if store is None or not ids:
        return False
    with store:
        in_line = _in_line(store, ids)
    return _offer_cards(language) if in_line else False


def first_cards(language, settings, data_dir=None, mine_line=None):
    """(A worker; D1's *Make cards*, once Connect is on.) The mine line's episodes — the first 20 of Current, there since
    setup's first scan, which logs nothing — logged as entering it by the user's own choice (`Store.enter_mine_line`,
    explicit, by "user"): Connect's inbox makes their jobs; then Connect kicked (`kick.kick`: nothing while it's off)
    -> the ids logged ([]: no library). Kantan-B2: the line's answer is kept before the log is written — while it is
    unanswered Connect holds every entry (`inbox.first_run_waits`), so a Connect already looking never passes these
    by; the log failing takes the answer back (the line asks again). Kantan-B2b: the jobs its *Not now* set aside are
    queued again first (`actions.first_run_back`: mined in their old order, before the top 20's new ones).
    `mine_line` (ONB-1, *Your start*'s *Start*): the line set first by the store's own command
    (`Store.set_library_options`, in the same handle), so the log takes that many — 3 for *Try it small*."""
    from app import library_store
    from app.connect import actions, kick, library
    from app.path_utils import get_data_path, get_user_files_path
    from app.services import needs
    language = _language(language)
    store = library_store.open_store(language, data_dir or get_data_path(language), get_user_files_path(language),
                                     role="window")
    if store is None:
        return []
    answered = needs.answer(language, [needs.FIRST_CARDS])
    try:
        actions.first_run_back(language)             # (its failure takes the answer back too, as the log's)
        with store:
            if mine_line is not None:                    # ONB-1: the start's line, before the log reads it
                store.set_library_options(mine_line=int(mine_line))
            library.ensure_reader(store)                 # Connect's watermark first: what is logged next is read
            ids = store.enter_mine_line(by="user")
    except BaseException:
        if answered:
            try:
                needs.unanswer(language, [needs.FIRST_CARDS])
            except Exception as e:                       # the log's own failure is the one said
                print(f"Setup: the cards line's answer couldn't be taken back ({e})")
        raise
    try:
        kick.kick(settings or {})
    except Exception as e:                               # its next start reads the log anyway
        print(f"Setup: Connect wasn't started now ({e})")
    return ids


# --- ONB-1: *How would you like to start?* (Sonic § 102 / § 105, 2026-11-26; the words and the sizes PROVISIONAL) ---- #
# The page after *Your list*, shown while D1's *Make cards for your first 20 episodes?* line waits for a yes and Connect
# is on: its *Start* is that yes. A start is two existing knobs set together through their owners — Connect's
# *Keep up to N cards waiting* (`connect_backlog_cap`, this language's) and the store's *Mine automatically: the top N*
# (`mine_line`, the store's option) — plus PRESTUDIED-MINE's switch for the third. Nothing is decided here.
START = "start"                 # its page id (after PAGES: not one of the six every profile is shown)
STARTS = ("small", "full", "prestudied")
START_DEFAULT = "full"          # today's start, pre-picked (§ 102 4)
START_SIZES = {"small": (3, 50), "full": (20, 300), "prestudied": (20, 300)}     # (mine line, Keep up to) — § 102 3
PRESTUDIED_KEY = "connect_prestudied_only"      # PRESTUDIED-MINE's switch (*Mine only episodes I've pre-studied*)


def prestudied_here():
    """Is PRESTUDIED-MINE in this Surasura (its key in the settings' defaults)? *Pre-studied only* shows only then."""
    from app import settings_manager
    return PRESTUDIED_KEY in settings_manager.DEFAULT_SETTINGS


def starts():
    """The starts this Surasura offers, in the page's order."""
    return tuple(s for s in STARTS if s != "prestudied" or prestudied_here())


def start_offered(settings, language):
    """(A worker: a small file read.) Does setup show *Your start*? Connect is on (`settings_manager.connect_on`, the
    one rule) and D1's first-cards line is offered and not answered — the question its *Start* answers. *Set up again*
    after a yes, or Connect off, -> False (*Generate* closes setup, as before)."""
    from app import settings_manager
    from app.services import needs
    if not settings_manager.connect_on(settings or {}):
        return False
    language = _language(language)
    try:
        return needs.FIRST_CARDS in needs.read_offers(language) and \
            needs.FIRST_CARDS not in needs.read_answered(language)
    except Exception as e:
        print(f"Setup: the first-cards line couldn't be read ({e})")
        return False


def _start_writes(answers, settings, language):
    """`writes`' START branch: this language's *Keep up to* and PRESTUDIED-MINE's switch, each only when it moves."""
    from app.connect.settings_values import cap_of, cap_value
    start = (answers or {}).get("start")
    if start not in starts():
        raise ValueError(f"not a start: {start!r}")
    _line, cap = START_SIZES[start]
    out = {}
    current = settings.get("connect_backlog_cap", 300)
    if cap_of(current, language) != cap:
        out["connect_backlog_cap"] = cap_value(current, language, cap)
    if prestudied_here() and (settings.get(PRESTUDIED_KEY) is True) != (start == "prestudied"):
        out[PRESTUDIED_KEY] = start == "prestudied"
    return out


def _cap_update(language, cap):
    """The settings service's `update` for *Keep up to*: this language's cap re-applied onto the file as it is when
    written (another language's kept) — Settings' own merge (`settings_catalog._per_language`)."""
    def update(settings):
        from app.connect.settings_values import cap_value
        settings["connect_backlog_cap"] = cap_value(settings.get("connect_backlog_cap", 300), language, cap)
    return update


def start_items(language, sizes=None):
    """(A worker: one read-only look at the store.) The episodes each start would cover, by Connect's own rule
    (`connect.library.mine_line(store, n)`: Current's top N available) -> {start: [item ids]}; {} with no library."""
    from app.connect import library
    sizes = sizes or {s: START_SIZES[s][0] for s in starts()}
    store = _window_store(_language(language), role="reader")
    if store is None:
        return {}
    with store:                                          # (one read per size: full and pre-studied share theirs)
        by_n = {n: list(library.mine_line(store, n)) for n in set(sizes.values())}
    return {s: list(by_n[n]) for s, n in sizes.items()}


def start_numbers(items, view, per_day):
    """Pure. *Your start*'s numbers from `start_items`' ids and the window's view (`view_rows.View`: its rows'
    episodes carry the plan's *N new*) -> {"top": the first episode's title (None: nothing to show), "top_labels": its
    episodes' labels among the small start's, "per_day", and per start {"episodes", "titles", "cards" (the summed
    *N new*; None while any is unknown: the list still being made), "days" (cards ÷ per day, rounded up; None as
    cards)}}. One walk of the view's episodes, keeping only the starts' ≤ 20 ids (a set), ending once all are found."""
    import math
    wanted = {i for ids in (items or {}).values() for i in ids}
    by_id = {}
    for row in (getattr(view, "rows", None) or ()) if wanted else ():
        for ep in row.episodes:
            if ep.id in wanted:
                by_id[ep.id] = (row, ep)
        if len(by_id) == len(wanted):
            break
    per_day = per_day if isinstance(per_day, int) and per_day > 0 else None
    out = {"top": None, "top_labels": (), "per_day": per_day}
    for start, ids in (items or {}).items():
        hits = [by_id[i] for i in ids if i in by_id]
        news = [ep.n_new for _row, ep in hits]
        cards = sum(news) if hits and all(isinstance(n, int) for n in news) else None
        out[start] = {"episodes": len(ids), "titles": len({row.work_id for row, _ep in hits}), "cards": cards,
                      "days": math.ceil(cards / per_day) if cards is not None and per_day else None}
    first = [by_id[i] for i in (items or {}).get("small", ()) if i in by_id]
    if first:
        top = first[0][0]
        out["top"] = top.title
        out["top_labels"] = tuple(ep.label for row, ep in first if row.work_id == top.work_id)
    return out


def start_cards(language, settings, start, data_dir=None):
    """(A worker.) *Start*: the yes D1's line waits for, with the start's mine line (`first_cards(mine_line=)`) — Connect
    then makes the cards of that many episodes, kept up to the start's cap (written on the window's thread first,
    `save(START)`). A small start's yes also offers ONB-4's one-time *Ready for more?* (`needs.MORE_CARDS`: listed once
    its cards are nearly studied, `needs._more_entry`); an offer that can't be written is said in the log only (the
    start itself is made). -> the ids logged."""
    if start not in STARTS:
        raise ValueError(f"not a start: {start!r}")
    ids = first_cards(language, settings, data_dir, mine_line=START_SIZES[start][0])
    if start == "small" and ids:
        from app.services import needs
        try:
            needs.offer(_language(language), needs.MORE_CARDS)
        except Exception as e:                           # the seen file held or newer: no *Ready for more?*
            print(f"Setup: Ready for more? couldn't be offered ({e})")
    return ids


def more_cards(settings_service, writer, language):
    """(A worker: both queue.) ONB-4's *Next 20 episodes*: the full start's two knobs through their owners — this
    language's *Keep up to* raised to the full start's 300 (`_cap_update`, as `save(START)` writes it; never lowered:
    a cap set higher, or none (0), stays) and on disk first (`flush`: Connect, told once the line moves, reads it at
    its step), then the store's line to its 20 (`Writer.set_options`, Settings' own row: the files that cross it
    logged, Connect told after it). PRESTUDIED-MINE's switch is left as it is (the learner's own since). -> the
    writer's command number, or None when the store can't be written now (`Writer.reason`: nothing written)."""
    from app.connect.settings_values import cap_of
    from app.services.settings import thaw
    if writer is None or writer.reason() is not None:
        return None
    language = _language(language)
    line, cap = START_SIZES["full"]
    if 0 < cap_of(thaw(settings_service.get()).get("connect_backlog_cap", 300), language) < cap:
        settings_service.set({}, update=_cap_update(language, cap), keys=("connect_backlog_cap",))
        settings_service.flush(10)
    return writer.set_options(mine_line=line)


NOTHING_TO_COUNT = {"empty": "library"}     # `level_numbers`' answers when nothing can be counted (Disc-T1): no
ONLY_ARRIVALS = {"empty": "arrivals"}       # show or book at all · only New arrivals' (kept, never counted)


def _nothing_to_count(language):
    """NOTHING_TO_COUNT / ONLY_ARRIVALS when the library store is there and holds no title the count reads (Current,
    Soon, 6+ Months: `library_store.ANALYSED`), else None — a title there, no store yet or one that can't be read (the
    shows may still be coming: *Counting*). A read-only look, as `library_rows`'."""
    from app import library_store
    from app.path_utils import get_data_path, get_user_files_path
    try:
        store = library_store.open_store(language, get_data_path(language), get_user_files_path(language),
                                         role="reader")
    except Exception:
        return None
    if store is None:
        return None
    try:
        tiers = {t for (t,) in store.conn.execute(
            f"SELECT DISTINCT tier FROM items WHERE tier IN ({', '.join('?' * len(LISTED_TIERS))})", LISTED_TIERS)}
    except Exception:
        return None
    finally:
        store.close()
    if tiers & set(library_store.ANALYSED):
        return None
    return dict(ONLY_ARRIVALS if tiers else NOTHING_TO_COUNT)


def level_numbers(settings, language):
    """(A worker.) The last page's numbers, from the Rarity slider's own recipe -> {"bands" [band keys, slider order],
    "chosen", "automatic", "auto_band" (the band Automatic picks: D13's rule, `word_selection.auto_band`), "words",
    "coverage" (0–100), "every_hours" (None when it can't be said) for the chosen band, and "numbers" {band: {"words",
    "coverage", "every_hours"}} for every band}; None while nothing is counted yet (the shows still being read);
    NOTHING_TO_COUNT / ONLY_ARRIVALS when nothing could be: no show or book in the library, or only New arrivals'
    (Disc-T1: never *Counting* for good). `automatic` and the band are the page's preselects (`preselect`)."""
    numbers = _level_numbers(settings, language)
    if numbers is None:
        return _nothing_to_count(language)
    return numbers


def _level_numbers(settings, language):
    from app import analyzer, library_store, token_index, word_selection
    from app.path_utils import get_data_path, get_user_files_path
    from app.zh_script import effective
    settings = settings or {}
    logic = settings.get("logic") or {}
    sel = logic.get("selection") or {}
    user_files = get_user_files_path(language)
    try:
        if not os.path.exists(token_index.store_path_for(language)):
            return None                                       # nothing indexed: never a store made just to look
        token_index.prepare_preview(language, user_files)
        for key in ("names_recurring", "names_kanji", "names_work_terms"):     # as the level chip sets them
            analyzer.LOGIC[key] = bool(logic.get(key, True))
        script = effective(language, settings.get("zh_script", "asis"))
        store = token_index.open_store(language)
        try:
            freqs = token_index.preview_frequencies(store, language, user_files, script)
            if freqs is None:
                return None
            previews = word_selection.band_previews(
                freqs, sel.get("bands_ppm"), sel.get("min_count", word_selection.DEFAULT_MIN_COUNT),
                freqs["total_tokens"] / (store.file_count() or 1),
                sel.get("minutes_per_file", word_selection.MINUTES_PER_FILE),
                sel.get("chars_per_minute", word_selection.DEFAULT_CHARS_PER_MINUTE))
        finally:
            store.close()
        try:
            remembered = library_store.read_auto_band(language, get_data_path(language))
        except Exception:
            remembered = None
        try:
            auto = word_selection.auto_band(previews, sel.get("auto_max_words", word_selection.DEFAULT_AUTO_MAX_WORDS),
                                            remembered=remembered)
        except (TypeError, ValueError):                       # a hand-edited line: your own band (`automation.level`)
            auto = None
    except Exception as e:
        print(f"Setup: the level couldn't be counted ({e})")
        return None
    if not previews:
        return None
    level = preselect(settings, language)["level"]
    saved = sel.get("band") if sel.get("band") in previews else word_selection.BANDS_ORDER[0]
    auto = auto or saved
    chosen = auto if level["automatic"] else saved
    numbers = {band: {"words": int(p["word_count"]), "coverage": float(p["coverage_percent"]),
                      "every_hours": p["hours_between"]} for band, p in previews.items()}
    return dict({"bands": [b for b in word_selection.BANDS_ORDER if b in previews], "chosen": chosen,
                 "automatic": bool(level["automatic"]), "auto_band": auto, "numbers": numbers}, **numbers[chosen])


# --- the jobs ----------------------------------------------------------------------------------------------------- #
def first_sync(registry, settings, language, decks, on_end, automation=None):
    """*Next* on From Anki: the user's first known-words sync of `decks`, as the Anki window's *Sync now* runs it — an
    `anki-sync` job (append-only; the automatic sync never starts beside it), its result told to the automation service
    and then `on_end(result)` on the job's thread. -> the Job, or None: no deck, or an update holds Surasura's children
    (nothing submitted)."""
    from app import anki_connect, anki_window
    from app.services.automation import SYNC_LABEL
    decks = [str(d) for d in (decks or []) if str(d).strip()]
    if not decks:
        return None
    settings = settings or {}
    _saved, chosen, suspended = anki_window.saved(settings, language)
    url = anki_connect.address(settings)
    return anki_window.submit(registry, SYNC_LABEL, lambda: _first_sync(language, url, decks, chosen, suspended),
                              on_end, automation, language)


def _first_sync(language, url, decks, chosen, suspended):
    """(The job's thread.) The sync, after a dated copy of the user's KnownWord.json (CLAUDE.md §4,
    `path_utils.backup_to_trash`; AD-5): `anki_sync.sync` only appends and keeps none, and this first one runs on a
    *Next* over decks the wizard preselected. Taken under the known-words lock the sync then holds itself (a
    thread holding it is never refused), so the copy is the file the sync writes onto. No copy, no sync."""
    from app import anki_sync, anki_window, path_utils
    held, refused = anki_sync.hold_known_words(language, "Anki known-words sync")
    if refused is not None:
        return anki_sync.SyncResult(mode="full", error=refused[0], busy=True, held_by=refused[1],
                                    total_known=anki_sync.count_known(language))
    try:
        try:
            path_utils.backup_to_trash(os.path.join(path_utils.get_user_files_path(language), anki_sync.KNOWN_FILE))
        except OSError as e:
            return anki_sync.SyncResult(mode="full", error=f"Could not keep a copy of your known words first, so "
                                        f"nothing was changed: {e}", total_known=anki_sync.count_known(language))
        return anki_window.run_sync(language, url, decks, chosen, suspended)
    finally:
        if held is not None:
            held.release()


def generate(services):
    """(A worker: it writes the settings first.) *Generate* on the last page: the window's own Generate
    (`services.generate()`) -> True when it was accepted."""
    try:
        return services.generate() is not None
    except Exception as e:
        print(f"Setup: Generate couldn't be asked for ({e})")
        return False


# --- ONB-3: *What are you watching right now?* (Sonic ~13:4x: his shows by date, the newest pre-picked, a search) --- #
WATCHING_SHOWN = 8                                        # the tiles shown at once; the search finds the rest


def watching_rows(language, rows, limit=WATCHING_SHOWN):
    """(A worker: one read of the store.) The page's tiles: New arrivals' rows still to watch (`rows`, the view's
    `arrivals`; its *Already watched* group left out) newest first by their newest file's date (`Store.file_times`,
    one read of the tier), the first `limit` (top k, no sort of every title) -> [row, ...]. Equal dates — and a store
    that can't be read — keep the tray's own order."""
    import heapq
    rows = [r for r in rows or () if getattr(r, "group", "new") != "watched"]
    if not rows:
        return []
    times = {}
    store = _window_store(_language(language), role="reader")
    if store is not None:
        try:
            with store:
                times = store.file_times("arrivals")
        except Exception as e:                            # (the tray's order then: never no page)
            print(f"Setup: the shows' dates couldn't be read ({e})")
    order = {id(r): n for n, r in enumerate(rows)}
    return heapq.nlargest(limit, rows, key=lambda r: (max((times.get(i, 0) for i in r.item_ids), default=0),
                                                      -order[id(r)]))


def watching_search(language, rows, query, limit=WATCHING_SHOWN):
    """(A worker.) The page's search box: the store's own search (`Store.search`, the window's search's folded keys,
    romaji titles among them) over New arrivals alone -> the first `limit` of `rows` (the view's `arrivals`, *Already
    watched* left out) it found, in the tray's order; [] for an empty query, no store or no hit."""
    if not (query or "").strip():
        return []
    store = _window_store(_language(language), role="reader")
    if store is None:
        return []
    with store:
        work_ids, item_ids = store.search(query, tiers=("arrivals",))
    works, items = set(work_ids), set(item_ids)
    out = []
    for r in rows or ():
        if getattr(r, "group", "new") != "watched" and (r.work_id in works or any(i in items for i in r.item_ids)):
            out.append(r)
            if len(out) >= limit:
                break
    return out


def watching_place(writer_place, writer_watched, row, episode=0):
    """The pick, through New arrivals' own calls: `writer_place(ids, "top")` (Current's top: the store's `place`)
    and, for *I'm on episode N* (`episode`: the index of the one he is on), `writer_watched(the earlier ids)` — the
    store's Watched record. -> the show's last item id (the sort's first Current pick goes in under it), or None."""
    ids = list(getattr(row, "item_ids", None) or ())
    if not ids:
        return None
    if writer_place(ids, "top") is None:
        return None
    episodes = list(getattr(row, "episodes", None) or ())
    before = [ep.id for ep in episodes[:max(0, int(episode or 0))]]
    if before:
        writer_watched(before)
    return ids[-1]
