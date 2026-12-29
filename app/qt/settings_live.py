"""Settings' live rows (W3.3 P4; the RUNBOOK's P4 row; the register's S2, S4, S6, N6, N9, N12): the words and buttons
the page leaves to its slots (`SettingsPage.custom_row`) and the live parts of a few of its own rows.

`Live(page)` is made by the page. Every read runs on a worker (`bridge.run_in_worker`: the reads are the plain
functions at the top, Qt-free); the GUI thread only paints the answer, and repaints only what changed (S19).

- **The route** (S3: ★ Your setup's five lines retired): its answers read again (`page._show_route`) when what they
  name moves — the known-words count a worker read, Anki's state, Connect's line, the language.
- **Level:** while *Automatic* is on, the slider shows `automation.level()`'s band (read on a worker, never written:
  S2); under it the readout (`readout`: ≈N words · N % *of your content* · about every N hours: S4) from
  `word_selection.band_previews` over the token store, read again when a level key, the library or the known words
  change; no store yet → no readout (the band names only).
- **Connection (Anki):** the emerald and its word (S6) — from the automation's last sync, or from *Check*'s look
  (`anki_connect.probe`, loopback) — and *Check* (also the status service's refresh). **Connections:** hato installed
  or not (its entry in the shared tools folder) — not found, *Find hato…* (Michi-HD, PROVISIONAL): its folder picked,
  `tools_found.open_hato` on a worker (hato opened once from there, so it connects itself), then its entry looked at
  every `CONNECT_EVERY_S` on a worker up to `CONNECT_WAIT_S`, the press live throughout; the bar says how it went.
  jimaku *coming with hato*, AniList and More from Houseki *coming later*; no buttons (logos: package PL).
- **App:** *Text size*: the page saves it and *Restart now to apply?* is asked — *Restart now* closes the window the
  quit's way and the same program starts again on this tab (the shell's `restart`), *Later* says *Restart to apply*
  (`LIVE_TEXT_SIZE` on: the shell's `set_text_size` or `set_look` — it saves — then `page.restyle()`). *Motion* saved
  by the page and set on the motion clock at once.
  *Offer {version} again* beside *Update automatically* while `updates.skipped()` names a newer version. *Folders*'
  *Data folder* and *Logs* open theirs; *Version*'s *Copy* puts the version on the clipboard (a9.1) — and, while the
  last update check couldn't check (UPDATE-SAYS: the update state's `check_failed`, *Check for updates* on), *Couldn't
  check for updates*, its ? (why, and when it tried) and *Check again* (`updates.check_again` on the press's worker: its
  arc turns until the check answers; a release found opens the update's sheet, else the bar says how it went); **Data
  credits** opens a layer-3 card (Esc, the mouse's Back, a click outside or *Done* close it; never modal: N6) with `credits.data_credits()` in read-only text, README's names it lacks
  (S11), and the licence line; the licence line also stands under the row (none → nothing).
- **Export:** each row asks what `exports.NEEDS` names — the format in a small layer-2 pop under its button, 2.4's
  warning through `confirm.ask`, the file with `QFileDialog` — then runs on a worker; the bar says the outcome in
  `exports`' words. One at a time; the pressed Export's arc turns while it is read and while it writes (round 8 row
  45: never greyed), *Exporting …* held in the bar while it writes.

What the bar says goes to the shell's bottom bar (`windows.say_in_bar`); a page with no shell shows it in the row's own
help line.
"""
import html
import os
import time

from PyQt6.QtCore import QEvent, QObject, QPoint, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout

from app import ankiconnect_addon, settings_manager, theme
from app.qt import addon_steps, applog, bridge, confirm, motion, shadow, strings, style, windows
from app.qt import press as qpress
from app.qt import settings_catalog as catalog
from app.qt import settings_controls as sc
from app.qt import settings_strings as S
from app.qt.tooltip import AboutMark
from app.services import settings as settings_service
from app.services import window_idle

# The rows that show the level read's answer (`read_level`: every band's numbers over the token store, 0.7 s of a
# worker's Python cold): it is first asked when one of them is built, never at the page's making — opened at Anki &
# mining, a read made then held Python's lock against every slice of the build for 1.3–2 s (SETTINGS-OPEN)
LEVEL_ROWS = ("level",)
EXPORTS = {"export_frequency_list": "frequency_list", "export_reading_words": "reading_words",
           "export_sentence_list": "sentence_list"}
COMING = {"jimaku": S.COMING_WITH_HATO, "anilist": S.COMING_LATER, "more_from_houseki": S.COMING_LATER}
PROBE_TIMEOUT = 3                    # s: *Check*'s look at AnkiConnect (a worker's)
# *Text size* applied live with the page alive took a median 813 ms (max 1056) on this desktop (P4, 2026-10-15): over
# G1.2-21's ~300 ms, so the row saves the size and says *Restart to apply* (the lead's ruling; M4.1 may bring it back).
# Laptop fixes row 15 (2026-10-21) kept it off — Current's, Finished's, Needs you's and the ported windows' cards set
# their sizes once, as they are built, and none has a restyle — and asks *Restart now to apply?* instead
LIVE_TEXT_SIZE = False


# --- the reads (each a worker's call; Qt-free) ----------------------------------------------------------------------- #
def read_known(automation, language):
    """(the known-words count or None, the automation's last sync state or None): the automation's own count for this
    language when it has one, else KnownWord.json counted (`anki_sync.count_known`)."""
    state = automation.state() if automation is not None else None
    sync = getattr(state, "sync", None)
    known = getattr(state, "known", None) if getattr(state, "language", None) == language else None
    if known is None:
        from app import anki_sync
        known = anki_sync.count_known(language)
    return known, sync


def read_status(status):
    """The status service's snapshot (its lock: a worker's)."""
    return status.snapshot()


def read_previews(settings, language):
    """Every band's numbers (`word_selection.band_previews`) over the token store, as the Rarity slider reads them; None
    while there is no store or nothing in it."""
    from app import token_index
    if not os.path.exists(token_index.store_path_for(language)):
        return None                                      # none yet: never one made by a look
    from app import analyzer, word_selection
    from app.path_utils import get_user_files_path
    from app.zh_script import effective
    logic = settings.get("logic") or {}
    sel = logic.get("selection") or {}
    for key in ("names_recurring", "names_kanji", "names_work_terms"):      # as the Tk refresh and `level` set them
        analyzer.LOGIC[key] = bool(logic.get(key, True))
    store = token_index.open_store(language)
    try:
        freqs = token_index.preview_frequencies(store, language, get_user_files_path(language),
                                                effective(language, settings.get("zh_script", "asis")),
                                                settings)       # (its one read, never settings.json again)
        if freqs is None:
            return None
        min_count = sel.get("min_count", word_selection.DEFAULT_MIN_COUNT)
        previews = word_selection.band_previews(
            freqs, sel.get("bands_ppm"), min_count, freqs["total_tokens"] / (store.file_count() or 1),
            sel.get("minutes_per_file", word_selection.MINUTES_PER_FILE),
            sel.get("chars_per_minute", word_selection.DEFAULT_CHARS_PER_MINUTE))
        for band, word in band_words(freqs, sel.get("bands_ppm"), min_count).items():
            if previews.get(band) is not None:
                previews[band]["word"] = word
        return previews
    finally:
        store.close()


def band_words(freqs, bands_ppm=None, min_count=None):
    """{band: the word over its stop} (S5, Level's control): the commonest unknown word a band adds to the commoner
    one before it — a count under that band's floor and at its own — or None. In `freqs["unknown"]` (most
    uses first, as `token_index.preview_frequencies` sorts it): a bisection per band; a phrase row's name is its
    words."""
    import bisect
    from app import word_selection
    if min_count is None:
        min_count = word_selection.DEFAULT_MIN_COUNT
    total, unknown = freqs.get("total_tokens", 0), freqs.get("unknown") or ()
    words, ceiling = {}, float("inf")
    for band in word_selection.BANDS_ORDER:
        floor = word_selection.band_floor_count(band, total, bands_ppm, min_count)
        i = bisect.bisect_right(unknown, -ceiling, key=lambda entry: -entry[1])     # the first under the ceiling
        word = None
        if i < len(unknown) and unknown[i][1] >= floor:
            word = str(unknown[i][0]).split("|")[0]
        words[band] = word
        ceiling = min(ceiling, floor)
    return words


def read_level(settings, language):
    """(the band `automation.level` shows, automatic, every band's numbers or None, what picks the words —
    `automation.choice`'s (mode, n), WL-4)."""
    from app.services import automation
    settings = settings_service.thaw(settings)
    band, auto = automation.level(settings, language)
    return band, auto, read_previews(settings, language), automation.choice(settings, language)


def probe_anki(settings):
    """*Check*: AnkiConnect asked once at the one address every Anki caller reads (loopback only) -> `probe`'s dict;
    when nothing answered, its `running` too (an Anki process seen: AnkiConnect may be missing — the wizard's look)."""
    from app import anki_connect
    return ankiconnect_addon.look(anki_connect.address(settings_service.thaw(settings)), timeout=PROBE_TIMEOUT)


def read_profile(settings):
    """ANKI-PROFILE: (the Anki profile Connect works in, the one open in Anki now), None for each it can't say: the
    setup record and one request to Anki."""
    from app import anki_connect
    from app.connect import setup
    mine = setup.anki_profile()
    if os.environ.get("SURASURA_NO_ANKI_SYNC"):
        return mine, None
    try:
        name = anki_connect.invoke("getActiveProfile", anki_connect.address(settings_service.thaw(settings)),
                                   timeout=PROBE_TIMEOUT)
    except anki_connect.AnkiError:
        name = None
    return mine, name if isinstance(name, str) and name else None


def read_hato():
    """hato's version from its entry in the shared tools folder ("" when it names none), or None: not installed — the
    one look (`services.tools_found`, B2-7)."""
    from app.services import tools_found
    return tools_found.hato_version()


def read_hato_update(version):
    """Hato-UP: hato's own daily update as the row says it, for the hato installed (`hato_update.status`: one small
    file read) -> (word, latest) or (None, None)."""
    from app.services import hato_update
    return hato_update.status(version)


def read_piyo(language):
    """Kantan-B2 (AUDIT A4, finding 10): Piyo's newest kept round, (when, how many words) or None
    (`practice_rounds.last_round`: one folder listing and a small read)."""
    from app import practice_rounds
    return practice_rounds.last_round(language)


def read_speech(settings, language):
    """(A worker.) YT3-ROW: Anki Miner's speech model as YT3's gate finds it (`hearing.model_missing`: its own kept
    answers, never a download) -> the page's ctx token that dims *Hear auto-captions* (`catalog.SPEECH`), None (it
    hears; the module absent), or SPEECH_UNASKED (it couldn't be asked now: the row stays as it was)."""
    try:
        from modules.youtube_downloader import hearing
    except ImportError:
        return None
    why = hearing.model_missing(settings, language)
    if why == hearing.UNASKED:
        return SPEECH_UNASKED
    return catalog.SPEECH["speech_large" if why == hearing.SMALL else "speech"] if why else None


SPEECH_UNASKED = "speech:unasked"
SPEECH_AGAIN_S = 60     # an ask that couldn't reach Anki Miner (busy mining) waits this long before the next show asks


def read_tidies(language):
    """Kyou-SH3 part 2: *Put back…*'s list — the last 10 tidies (`tidy.act_past`: Connect's ledger, no Anki); [] when
    None when it can't be read."""
    from app.connect import tidy
    try:
        return tidy.act_past(language)
    except Exception as e:                          # (a ledger too new or locked: no answer, the door as it was)
        applog.log("settings", f"the past tidies: {e}")
        return None


def _nothing_new():
    """REMAKE: Tidy's words when no card waits unstudied (read late: `app.connect` stays off the import path)."""
    from app.connect import tidy
    return tidy.NOTHING_NEW


PUT_BACK_KEY = "settings:connect_tidy:put-back"       # its own press: *Tidy now* working doesn't silence it


def read_sound(language, settings=None):
    """(A worker.) AUDIO-FILL: *Add sound*'s count as Connect last kept it (`card_sound.counted`: one ledger row), with
    whether the AI voice is on (`voice`) and how far ahead it voices (`days`) — SETTINGS-PASS — or None (none kept
    yet, Connect absent, a read that failed)."""
    try:
        from app.connect import card_sound
        got = card_sound.counted(language)
        if got is not None:
            got = dict(got, voice=card_sound._voice_on(settings, language), days=card_sound.days_of(settings))
        return got
    except Exception:
        return None


def sound_count_line(got):
    """*Add sound*'s count beside its button, or "" (none kept yet: nothing shown). With no real sound to add and cards
    waiting for the AI voice (on), it says so and when they get it (SETTINGS-PASS: "every card has it" read as if
    the silent cards were done)."""
    if not got:
        return ""
    n = int(got.get("real") or 0)
    if n:
        return S.SOUND_COUNT_ONE if n == 1 else S.SOUND_COUNT.format(n=n)
    ai = int(got.get("ai") or 0)
    if ai and got.get("voice"):
        ahead = S.SOUND_AHEAD.get(got.get("days"), S.SOUND_AHEAD_DAYS.format(n=got.get("days")))
        return S.SOUND_WAIT_AI_ONE.format(ahead=ahead) if ai == 1 else S.SOUND_WAIT_AI.format(n=ai, ahead=ahead)
    return S.SOUND_COUNT_NONE


def sound_count_tip(got):
    """The count's hover: the silent cards and why each is (`card_sound._whys`), under when they were counted."""
    voice = (got or {}).get("voice")
    short = lambda text: text if len(text) <= 48 else text[:47] + "…"       # (up to 12 cards in one bubble)
    lines = [(S.SOUND_WHY_VOICE_OFF if w["why"] == "ai" and not voice else S.SOUND_WHY[w["why"]]).format(
        word=w.get("word") or "?", heard=short(w.get("heard") or "…")) for w in (got or {}).get("why") or ()
        if w.get("why") in S.SOUND_WHY]
    return "\n".join([S.SOUND_COUNT_TIP] + lines)


def sound_words(got):
    """*Add sound*'s answer in plain words, where no toast can show it (a page with no window)."""
    n = int(got.get("real") or 0)
    if n:
        return strings.NEEDS_SOUND_ADDED_ONE if n == 1 else strings.NEEDS_SOUND_ADDED.format(n=n)
    return got.get("say") or strings.NEEDS_SOUND_NONE


def tidy_line(past):
    """One past tidy in *Put back…*'s menu: when (your clock), how many cards, and whether it went back already."""
    from app.connect import tidy, undo
    at = undo._epoch(past.get("at") or "")
    when = "" if at is None else time.strftime("%d %b %H:%M", time.localtime(at)).lstrip("0")
    n = int(past.get("cards") or 0)
    line = S.TIDY_PAST_ONE.format(when=when) if n == 1 else S.TIDY_PAST.format(when=when, n=n)
    return line + {tidy.PUT_BACK: S.TIDY_PAST_BACK, tidy.GONE: S.TIDY_PAST_GONE}.get(past.get("can"), "")


def open_hato(folder, settings):
    """*Find hato…*: hato in `folder` started so it connects (`tools_found.open_hato`) -> (its folder, an answer now)."""
    from app.services import tools_found
    return tools_found.open_hato(folder, settings)


def hato_seen(place):
    """The opened hato's entry, one look (`tools_found.hato_seen`) -> `Connected` or None."""
    from app.services import tools_found
    return tools_found.hato_seen(place)


def read_skipped(updates):
    return updates.skipped()


def read_update_state(updates):
    return updates.state()


def read_back(updates):
    return updates.back_version()


def read_licence():
    from app import credits
    return credits.licence_line()


def read_credits():
    """(DATA_CREDITS with JMdict's date — and the logos' credits, `all_credits`, where PL added them —, README's Data
    Credits names it lacks (S11), the licence line)."""
    from app import credits
    missing = []
    for folder in filter(None, credits._licence_folders()):
        try:
            with open(os.path.join(folder, "README.md"), encoding="utf-8-sig") as f:
                missing = credits.missing_from_credits(f.read())
            break
        except (OSError, UnicodeDecodeError):
            continue
    text = getattr(credits, "all_credits", credits.data_credits)()        # with the logos' credits once PL has them
    return text, missing, credits.licence_line()


def _version():
    from app import __version__
    return __version__


def _clock(epoch):
    return time.strftime("%H:%M", time.localtime(epoch))


def logs_folder():
    from app.connect import status
    return status.logs_folder()


def data_folder(language):
    """The language's data folder (2.4's *Data folder*), else the nearest one that exists."""
    from app.path_utils import get_data_path, get_user_file
    for path in (get_data_path(language), get_data_path(), get_user_file("")):
        if path and os.path.isdir(path):
            return path
    return None


def ready_to_export(export):
    from app import exports
    return exports.ready(export)


def run_export(export, language, fmt, dest, services=None):
    """(A worker.) One export; `services` (the window's): a journey being brought in — moves only, or a background
    Generate on its way (Sonic 2026-11-06, A) — is waited for first (`Services.journey_for_reading`), so the file holds
    the lists of the order as it stands."""
    from app import exports
    wait = getattr(services, "journey_for_reading", None)
    if wait is not None:
        wait("export")
    if export == "sentence_list":
        return exports.sentence_list(language, dest)
    return getattr(exports, export)(language, fmt, dest)


# --- the words (Qt-free) ------------------------------------------------------------------------------------------- #
def connection(report=None, sync=None):
    """Anki's state -> (lit, a key of `S.ANKI_WORDS`): from *Check*'s look when given, else the automation's last sync."""
    if report is not None:
        if report.get("ok"):
            return True, "connected"
        if report.get("timed_out"):
            return False, "busy"
        if report.get("version") is not None:
            return False, "denied"                       # Anki answered, and kept Surasura out
        if ankiconnect_addon.needs_addon(report):        # the wizard's rule: an Anki seen (or can't tell), no answer
            return False, "unsure" if report.get("running") is None else "no_addon"
        return False, "closed"
    return {"synced": (True, "connected"), "anki-closed": (False, "closed"), "failed": (False, "failed"),
            "syncing": (False, "syncing")}.get(sync, (False, "unknown"))


# S1 · Settings say why (Kantan-S1, PROVISIONAL): what a section needs while it's missing, from the Connection row's own
# answer (no read of its own) — never while Anki is unread or a Check is under way (never a wrong line)
# ("failed": a sync's own error, Anki open and answering — never "needs Anki")
NEEDS_ANKI = ("closed", "no_addon", "unsure", "denied", "busy")
KEEP_NEEDS = ("checking", "syncing")    # an answer on its way: the line stays as it is (no flicker at each sync)


def section_needs(section_id, anki, settings=None):
    """(the needs line, the row its *Show me* reveals) for `section_id` while something stands in its way, else None.
    `anki`: the Connection row's key (`connection`'s), None while unread. Card look with 順's switch off needs nothing
    from Anki (its fills hide with the switch, and the switch is the thing to turn on)."""
    if section_id == "card" and not catalog.value_of(settings or {}, "enable_junban"):
        return None
    if section_id in S.SECTION_WHY and anki in NEEDS_ANKI:
        return S.NEEDS_ANKI, "anki_connection"
    return None


def where(target):
    """*Show me*'s words for where it goes: the section › the row ("Anki & mining › Connection")."""
    section_id, row_id = catalog.locate(target)
    name = next(section.name for section in catalog.SECTIONS if section.id == section_id)
    return S.WHERE.format(section=name, row=catalog.ROW[row_id].label) if row_id else name


def _hours(hours):
    return f"{hours:.1f}".rstrip("0").rstrip(".") if hours < 10 else f"{round(hours):,}"


def readout(preview, choice=None):
    """The level's readout for one band's numbers ("" for none): S4's words, *of your content*. `choice`
    (`automation.choice`'s (mode, n), WL-4): while Coverage % or your word list picks, the line names it instead."""
    mode, n = choice or ("freq", None)
    if mode == "coverage" and n is not None:
        return S.READOUT_BY["coverage"].format(n=n)
    if mode == "list":
        return S.READOUT_BY["list"].format(n=n) if n is not None else S.READOUT_BY_LIST
    if not preview:
        return ""
    words, coverage = f"{preview['word_count']:,}", f"{preview['coverage_percent']:.1f}"
    hours = preview.get("hours_between")
    if hours and hours > 0:
        if hours < 1:
            return S.READOUT_MINUTES.format(words=words, coverage=coverage, minutes=max(1, round(hours * 60)))
        return S.READOUT_HOURS.format(words=words, coverage=coverage, hours=_hours(hours))
    return S.READOUT_NO_TIME.format(words=words, coverage=coverage)


def flat(text):
    """`exports`' box words on one line, for the bar."""
    return " ".join(str(text or "").split())


# --- the pops ------------------------------------------------------------------------------------------------------ #
class _Catcher(confirm.Scrim):
    """A click outside a pop closes it (the click goes no further); nothing painted."""

    def mousePressEvent(self, event):
        event.accept()
        self._on_click()

    def paintEvent(self, _event):
        pass


class _Backed(confirm.Scrim):
    """The credits card's dimmed room: a left click or the mouse's Back on it closes the card."""

    def mousePressEvent(self, event):
        event.accept()
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.BackButton):
            self._on_click()


class _Card(motion.Overlay):
    """What the two pops share: Esc and the mouse's Back close it (the window's router too, when it has one), its
    room's click closes it, `on_close` once."""
    focus = True

    def __init__(self, window, room, on_close=None):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._window = window
        self._on_close = on_close
        self.room = room(window, self.close)
        self.room.hide()
        self.shadow = shadow.Follower(self, self.shadow_name)
        self.hide()

    def open(self):
        self.place()
        self.room.show()
        self.room.raise_()                                # (the card's own raise comes once it shows, over its shadow:
        confirm._register(self._window, self)             # ... raised before, it stays under it on Windows)
        return super().open()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.BackButton:
            self.close()
            event.accept()
            return
        super().mousePressEvent(event)

    def closeEvent(self, event):
        super().closeEvent(event)
        self.room.hide()
        qpress.let_go(self.room)                          # (the room still filters the window until the loop deletes
        qpress.let_go(self)                               # ... it: kept until they go, Qt-C2)
        callback, self._on_close = self._on_close, None
        if callback is not None:
            callback()


class FormatPop(_Card):
    """A layer-2 pop under an Export button: which format (a `Choice`, 2.4's labels and tips) and *Save as…*."""
    how = "pop"
    shadow_name = "menu"

    def __init__(self, window, anchor, value, on_pick, on_close=None):
        from app import exports
        super().__init__(window, _Catcher, on_close)
        self.setObjectName("settingspop")
        self.setAccessibleName(exports.FORMAT_QUESTION)
        self._anchor = anchor
        self._on_pick = on_pick
        f = theme.text_factor(style.current()[1])
        box = QVBoxLayout(self)
        pad = round(14 * f)
        box.setContentsMargins(pad, pad, pad, pad)
        box.setSpacing(round(10 * f))
        question = QLabel(exports.FORMAT_QUESTION, self)
        question.setObjectName("confirmline")
        box.addWidget(question)
        self.choice = sc.Choice([(fmt, exports.FORMAT_LABELS[fmt], exports.FORMAT_TIPS[fmt]) for fmt in exports.FORMATS],
                                value if value in exports.FORMATS else exports.FORMATS[0],
                                tooltip=exports.FORMAT_QUESTION, name=S.EXPORT_FORMAT_NAME, parent=self)
        box.addWidget(self.choice)
        row = QHBoxLayout()
        row.addStretch(1)
        self.next = sc.Door(S.EXPORT_NEXT, tooltip=S.EXPORT_NEXT_TIP, parent=self)
        self.next.clicked.connect(lambda _c=False: self.pick())
        row.addWidget(self.next)
        box.addLayout(row)

    def place(self):
        self.ensurePolished()
        size = self.layout().totalSizeHint()
        w, h = size.width(), size.height()
        win = self._window
        at = self._anchor.mapTo(win, QPoint(self._anchor.width() - w, self._anchor.height() + 4))
        x = max(confirm.MARGIN // 2, min(at.x(), win.width() - w - confirm.MARGIN // 2))
        y = at.y() if at.y() + h <= win.height() else max(0, self._anchor.mapTo(win, QPoint(0, 0)).y() - h - 4)
        self.setGeometry(x, y, w, h)

    def pick(self):
        """The format chosen: closed without `on_close`, then `on_pick(format)`."""
        callback, self._on_pick = self._on_pick, None
        self._on_close = None
        fmt = self.choice.value()
        self.close()
        if callback is not None:
            callback(fmt)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.pick()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        style.paint_overlay(p, self.rect(), theme.RADII["menu"])
        p.end()


class CreditsCard(_Card):
    """Data credits (N6): a layer-3 card centred over the window — the credits in read-only text, the licence line, *Done*.
    Never modal."""
    how = "dialog"
    shadow_name = "dialog"

    def __init__(self, window, text, licence="", on_close=None):
        super().__init__(window, _Backed, on_close)
        self.setObjectName("settingscredits")
        self.setAccessibleName(S.CREDITS_NAME)
        f = theme.text_factor(style.current()[1])
        box = QVBoxLayout(self)
        pad = round(20 * f)
        box.setContentsMargins(pad, pad, pad, pad)
        box.setSpacing(round(10 * f))
        title = QLabel(S.CREDITS_TITLE, self)
        title.setObjectName("confirmtitle")
        box.addWidget(title)
        self.text = QPlainTextEdit(self)
        self.text.setReadOnly(True)
        self.text.setPlainText(text)
        self.text.setAccessibleName(S.CREDITS_TITLE)
        self.text.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        box.addWidget(self.text, 1)
        self.licence = QLabel(licence, self)
        self.licence.setObjectName("confirmline")
        self.licence.setTextFormat(Qt.TextFormat.PlainText)
        self.licence.setVisible(bool(licence))
        box.addWidget(self.licence)
        row = QHBoxLayout()
        row.addStretch(1)
        self.done = sc.Door(S.CREDITS_DONE, tooltip=S.CREDITS_DONE_TIP, parent=self)
        self.done.clicked.connect(lambda _c=False: self.close())
        row.addWidget(self.done)
        box.addLayout(row)

    def place(self):
        w = self._window
        size = style.current()[1]
        width = min(round(theme.size("dialog", size)), max(1, w.width() - 2 * confirm.MARGIN))
        height = max(1, min(round(560 * theme.text_factor(size)), w.height() - 2 * confirm.MARGIN))
        self.setGeometry((w.width() - width) // 2, max(0, (w.height() - height) // 2), width, height)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(style.qcolor(style.colours()["surface"]))
        radius = theme.RADII["dialog"]
        p.drawRoundedRect(QRectF(self.rect()), radius, radius)
        p.end()


LEVEL_AFTER_MS = 500    # BRIDGE-2: the level read this long after the first news that moves it (a word's write is
#                         two: the list's own and the known count read after it on the automation's worker)


# --- the live rows ------------------------------------------------------------------------------------------------- #
def ukai_steps(found):
    """*Add Ukai to your browser*'s ? (UKAI-SETUP): the steps for the first browser found (`found`: its ids, Chrome
    first) and a picture of its extensions page (Developer mode → Load unpacked, `app/assets/ukai_setup/`); no browser:
    the steps for Chrome, said to need Chrome or Edge. Nothing to do after an update (UKAI-STALE: Ukai reloads itself)."""
    from PyQt6.QtCore import QUrl
    from app import path_utils
    from app.services import ukai_setup
    browser = found[0] if found else "chrome"
    picture = path_utils.get_resource(os.path.join("app", "assets", "ukai_setup", f"{browser}.png"))
    head = S.UKAI_STEPS_HEAD.format(browser=S.UKAI_BROWSERS[browser]) if found else S.UKAI_STEPS_NO_BROWSER
    steps = [line.format(page=ukai_setup.PAGES[browser]) for line in S.UKAI_STEPS]
    out = [f"<p style='margin:0'><b>{html.escape(head)}</b></p>",
           f"<p style='margin:4px 0 0 0'>1. {steps[0]}</p>", f"<p style='margin:2px 0 0 0'>2. {steps[1]}</p>"]
    if os.path.isfile(picture):
        url = QUrl.fromLocalFile(picture).toString()
        out.append(f"<p style='margin:4px 0'><img src='{url}' width='{UKAI_PICTURE_W}'></p>")
    out += [f"<p style='margin:2px 0 0 0'>{n}. {line}</p>" for n, line in enumerate(steps[2:], 3)]
    return "".join(out)


UKAI_PICTURE_W = 260            # the ?'s picture: inside the bubble's 300 px (its files are drawn at twice this)


def _ukai_waits():
    """(A worker.) How many lines wait for Ukai to record (`connect.browser.waiting_lines`: one listing, one file a
    waiting job); 0 when none can be read."""
    try:
        from app.connect import browser
        return browser.waiting_lines()
    except Exception:
        return 0


def _want_ukai(shell, on):
    """(A worker.) The learner's choice of Ukai kept and said to the door (`ShellWindow.want_ukai`); a window without
    it (a test's) skips it. Never fails the press it follows: logged."""
    want = getattr(shell, "want_ukai", None)
    if want is None:
        return
    try:
        want(on)
    except Exception as e:
        applog.log("settings", f"Ukai's door: {e!r}")


def read_invitation(phone):
    """(A worker.) What *Link a phone*'s card shows -> ((text, seconds left, the QR code's rows), the state), or
    (why there is no code now, in words; the state)."""
    from app.piyo_phone import qr
    from app.piyo_phone.service import NotNow
    try:
        shown = phone.invitation()
    except NotNow as e:
        words = S.PHONE_NO_NETWORK if e.why == "network" else S.PHONE_FAILED.format(why=e)
        return words, phone.state()
    return (shown["text"], shown["left"], qr.matrix(shown["text"])), phone.state()


def _let_go(owner, signal, slot):
    """`slot` off `signal`, unless its `owner` went first: a window's children go in the order they were made, so a
    bridge made before the page goes before it, and a signal kept from a deleted object calls into freed memory (an
    access violation). The app's window makes its page area first; another order must not crash."""
    from PyQt6 import sip
    if sip.isdeleted(owner):
        return
    try:
        signal.disconnect(slot)
    except (TypeError, RuntimeError):                   # (already gone)
        pass


class Live(QObject):
    """The page's live rows. Made by `SettingsPage`; fills each slot as its row is built (`page.row_built`)."""

    moved = pyqtSignal(str)               # S13: a fact Tools' tiles read moved ("hato", "ukai")

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.shell = page.shell
        self.services = page.services
        self.store = page.store
        self.parts = {}                   # row id -> {name: the widget P4 put there}
        self.lines = {}                   # row id -> the help line P4 asked for (applied when the row is built)
        self.facts = {"known": None, "anki": None, "connect": None, "band": None, "auto": False, "previews": None,
                      "choice": None}
        self.said = []                    # every line said (the bar's or the row's), for the record
        self.card = None                  # the credits card while it is open
        self.phone_card = None            # *Link a phone* while it is open
        self.pop = None                   # an export's format pop while it is open
        self.asking = None                # *Restart now to apply?* while it is open (text size)
        self._known_asked = 0             # the newest news of the known count: a read asked, or one the automation told
        self._exporting = None            # the export row running (one at a time)
        self._checking = False
        self._level = {"busy": False, "again": False, "asked": 0, "stale": False, "held": False}
        controller = getattr(self.services, "controller", None)   # BRIDGE-2: the Generate state heard last (its end
        self._generating = controller.state() if hasattr(controller, "state") else None   # moves the level)
        self._moved = QTimer(self)        # BRIDGE-2: what moves the level, heard while Settings shows: one read
        self._moved.setSingleShot(True)   # `LEVEL_AFTER_MS` after the first news (a write's news come in pairs)
        self._moved.setInterval(LEVEL_AFTER_MS)
        self._moved.timeout.connect(lambda: self._level_moved(settled=True))
        self._format = None               # the format last chosen (the pop opens on it)
        self._copies = {}                 # A6: an AI app -> its Copy presses (the latest one sets the name back)
        self._finding = None              # *Find hato…*'s press while it goes (Michi-HD)
        self._hato_follow = None          # (hato's folder, until when its entry is looked at)
        self._profile_look, self._profile_busy = 0, False      # ANKI-PROFILE: the newest look asked, one under way
        self._piyo_window = None          # Kantan-B2: the window whose activation reads Piyo's last round again
        page.row_built.connect(self._built)
        page.language_set.connect(self._language)
        b = page.bridge
        b.settings_written.connect(self._written)
        b.status_changed.connect(self._status)
        b.automation_changed.connect(self._automation)
        b.indexed.connect(lambda _language: self._level_moved())            # new or changed files in the token store
        b.words_marked.connect(self._words_marked)                          # BRIDGE-2: Known, Ignore, Still learning
        b.generate_changed.connect(self._generated)                         # BRIDGE-2: a Generate's remembered band
        b.update_changed.connect(self._update_changed)
        page.installEventFilter(self)               # Kantan-B2: Piyo's last round read again as Settings shows
        self._speech = self._speech_asked = None    # YT3-ROW: (language, ctx token or None) once answered
        self._speech_asking = False                 # (one ask at a time: two Anki Miner checks side by side say busy)
        self._speech_unasked = None                 # (when the last ask couldn't reach it: `SPEECH_AGAIN_S`)
        page.looked.connect(self._paint_speech)     # (the look's ctx replaced: the kept answer put back, or asked)
        page.takes["text_size"] = self._text_size
        page.takes["app_motion"] = self._motion
        self._read_known()
        if any(row_id in page.rows for row_id in LEVEL_ROWS):
            self._read_level()            # (else asked when the first row that shows it is built: `_built`)
        self._run(read_hato, then=self._hato)
        self._run(read_licence, then=self._show_licence)
        self._read_skipped()
        updates = getattr(self.services, "updates", None)
        if updates is not None and hasattr(updates, "state"):
            self._run(read_update_state, updates, then=self._update_changed)
        status = getattr(self.services, "status", None)
        if status is not None and hasattr(status, "snapshot"):
            self._run(read_status, status, then=self._status)

    # --- plumbing -------------------------------------------------------------------------------------------------- #
    def _alive(self):
        from app.qt.settings_page import _alive
        return _alive(self.page)

    def _run(self, fn, *args, then=None, failed=None):
        """`fn(*args)` on a worker; `then(answer)` on the GUI thread while the page lives — sent after the page's first
        build turn (`SettingsPage.after_first_build`: at once after it)."""
        def done(answer):
            if then is not None and self._alive():
                then(answer)

        def fault(info):
            applog.log("settings", f"{getattr(fn, '__name__', 'a read')}: {info[1]}")
            if failed is not None and self._alive():
                failed(info)
        after = getattr(self.page, "after_first_build", None)
        if after is None:
            bridge.run_in_worker(fn, *args, then=done, failed=fault)
        else:
            after(lambda: bridge.run_in_worker(fn, *args, then=done, failed=fault))

    def _press(self, row_id, part, fn, *args, then=None, failed=None, busy=None, key=None):
        """Round 8 row 45: `row_id`'s button pressed — its arc turns, painted before `fn` goes to the worker (as `_run`
        then: `then` / `failed` while the page lives); a second press while it works does nothing. -> the press, or
        None (live already: nothing started)."""
        def done(answer):
            if then is not None and self._alive():
                then(answer)

        def fault(info):
            applog.log("settings", f"{getattr(fn, '__name__', 'a press')}: {info[1]}")
            if failed is not None and self._alive():
                failed(info)
        control = self.parts.get(row_id, {}).get(part)
        return qpress.run(control, key or f"settings:{row_id}", fn, *args, busy=busy, then=done, failed=fault,
                          win=self.shell)

    def _slot(self, row_id):
        """Where a row's live parts go: its own slot (a placeholder row) or its control's."""
        if row_id in self.page.slots:
            return self.page.custom_row(row_id)
        view = self.page.row(row_id)
        return view.slot if view is not None else None

    def _words(self, row_id, line, keep=True):
        """`row_id`'s help line set to `line` — only when it changed; `keep`: the page keeps what is in view in place."""
        self.lines[row_id] = line
        view = self.page.row(row_id)
        if view is None or view.help.text() == line:
            return
        if keep:
            with self.page._keeping(self.page._last):
                view.set_words(view.label.text(), line)
        else:
            view.set_words(view.label.text(), line)

    def say(self, text, row_id=None):
        """`text` in the bottom bar; a page with no shell bar shows it in `row_id`'s help line."""
        self.said.append(text)
        if self.shell is not None and hasattr(self.shell, "bar_line"):
            windows.say_in_bar(self.shell, text)
        elif row_id is not None:
            self._words(row_id, text)

    def _settings(self):
        return self.store.get()

    # --- a row built: its live parts ------------------------------------------------------------------------------- #
    def _built(self, row_id):
        row = catalog.ROW[row_id]
        if row_id in LEVEL_ROWS and not self._level["asked"] and not self._level["held"]:
            self._first_level_read()      # SETTINGS-OPEN: the level's first read waits for a row that shows it
        if row_id == "anki_connection":
            lit, key = self._anki_now()
            mark = sc.StatusMark(lit, S.ANKI_WORDS[key], tooltip=S.ANKI_TIP, name=row.label)
            check = sc.Door(S.CHECK, tooltip=S.CHECK_LIVE_TIP)
            check.clicked.connect(lambda _c=False: self.check())
            slot = self._slot(row_id).layout()
            slot.addWidget(mark)
            slot.addWidget(check)
            # AnkiConnect may be missing: *Copy code* + the three steps under the row's help (the wizard's same part),
            # and *Check* by itself once Anki answers (the shell's poll; armed by `_paint_anki`)
            view = self.page.row(row_id)
            steps = addon_steps.AddonSteps(lambda text, tip: sc.Door(text, tooltip=tip), "settingshelp",
                                           lambda text: self.say(text, row_id), view, url=self._anki_url,
                                           checked=self.check, timer=addon_steps.ticker(self.shell))
            (view.words if view.words is not None else view.layout()).addWidget(steps)    # under the row's help
            watch = addon_steps.Watch(view, addon_steps.ticker(self.shell), self._anki_url, self.check)
            self.parts[row_id] = {"mark": mark, "check": check, "steps": steps, "watch": watch}
            self._paint_anki()
        elif row_id == "anki_profile":                  # ANKI-PROFILE: the name, and *Use “B”* while another is open
            mark = sc.StatusMark(False, S.PROFILE_NONE, tooltip=S.PROFILE_NONE_TIP, name=row.label)
            use = qpress.room(sc.Door(row.label, tooltip=S.PROFILE_OPEN_TIP, name=row.label))     # (its words: painted)
            use.setVisible(False)
            use.clicked.connect(lambda _c=False: self.use_profile())
            slot = self._slot(row_id).layout()
            slot.addWidget(mark)
            slot.addWidget(use)
            self.parts[row_id] = {"mark": mark, "use": use}
            self._paint_profile()
            mark.installEventFilter(self)                 # (its fold opened: Anki asked then, never with the page)
        elif row_id == "connect_needs_miner":           # row 13: Anki Miner not found — the way to its card
            door = sc.Door(S.SET_UP_MINER, tooltip=S.SET_UP_MINER_TIP, name=f"{row.label}: {S.SET_UP_MINER}")
            door.clicked.connect(lambda _c=False: self.page.reveal("anki_miner"))
            self._slot(row_id).layout().addWidget(door)
            self.parts[row_id] = {"door": door}
        elif row_id == "hato":
            # (S1: named hato — under its plain name a screen reader hears "hato: not found", never "no subtitles")
            mark = sc.StatusMark(False, S.HATO_NOT_FOUND, tooltip=row.tip, name=S.ROW_TAGS["hato"])
            find = qpress.room(sc.Door(S.FIND_HATO, tooltip=S.FIND_HATO_TIP, name=S.FIND_HATO))
            find.clicked.connect(lambda _c=False: self.find_hato())
            find.setVisible(False)                      # until the look says hato isn't found
            slot = self._slot(row_id).layout()
            slot.addWidget(mark)
            slot.addWidget(find)
            self.parts[row_id] = {"mark": mark, "find": find, "tip": row.tip}
            if "hato" in self.facts:
                self._hato(self.facts["hato"])
        elif row_id == "ukai":                          # 鵜 Ukai (UKAI-S2, U9): paired or not, *Forget Ukai*
            mark = sc.StatusMark(False, S.UKAI_NOT_PAIRED, tooltip=row.tip, name=S.ROW_TAGS["ukai"])
            forget = qpress.room(sc.Door(S.FORGET_UKAI, tooltip=S.FORGET_UKAI_TIP, name=S.FORGET_UKAI))
            forget.clicked.connect(lambda _c=False: self.forget_ukai())
            forget.setVisible(False)                    # only while Ukai is paired
            slot = self._slot(row_id).layout()
            slot.addWidget(mark)
            slot.addWidget(forget)
            self.parts[row_id] = {"mark": mark, "forget": forget}
            if getattr(self.shell, "bridge", None) is not None:     # paired or forgotten while Settings is open
                window_bridge = self.shell.bridge               # (it outlives a page; a window that goes may take it first)
                signal, slot = window_bridge.ukai_paired, self._ukai_changed
                signal.connect(slot)
                self.destroyed.connect(lambda _o=None: _let_go(window_bridge, signal, slot))
            self._read_ukai()
        elif row_id == "ukai_setup":                    # 鵜 Ukai inside Surasura (UKAI-SETUP): a browser's button, the folder
            from app.services import ukai_setup
            slot = self._slot(row_id).layout()
            parts = {}
            for browser, name in S.UKAI_BROWSERS.items():
                door = qpress.room(sc.Door(name, tooltip=S.UKAI_BROWSER_TIP.format(browser=name,
                                                                                  page=ukai_setup.PAGES[browser]),
                                           name=f"{S.ROWS[row_id][0]}: {name}"))
                door.clicked.connect(lambda _c=False, b=browser: self.ukai_browser(b))
                door.setVisible(False)                  # until the look finds that browser here
                slot.addWidget(door)
                parts[browser] = door
            folder = qpress.room(sc.Door(S.UKAI_FOLDER, tooltip=S.UKAI_FOLDER_TIP,
                                         name=f"{S.ROWS[row_id][0]}: {S.UKAI_FOLDER}"))
            folder.clicked.connect(lambda _c=False: self.ukai_folder())
            slot.addWidget(folder)
            self.parts[row_id] = {**parts, "folder": folder, "found": []}
            self._run(ukai_setup.browsers, then=self._ukai_browsers)
        elif row_id == "piyo_phone_link":               # Piyo on the phone: how it stands, and *Link a phone…*
            mark = sc.StatusMark(False, S.PHONE_STARTING, tooltip=row.tip, name=row.label)
            door = qpress.room(sc.Door(S.PHONE_LINK, tooltip=S.PHONE_LINK_TIP, name=S.PHONE_LINK))
            door.clicked.connect(lambda _c=False: self.link_phone())
            slot = self._slot(row_id).layout()
            slot.addWidget(mark)
            slot.addWidget(door)
            self.parts[row_id] = {"mark": mark, "link": door}
            if getattr(self.shell, "bridge", None) is not None:
                window_bridge = self.shell.bridge
                changed, heard = window_bridge.phone_changed, self._phone_changed
                changed.connect(heard)
                self.destroyed.connect(lambda _o=None: _let_go(window_bridge, changed, heard))
            self._read_phone()
        elif row_id in COMING:
            hint = QLabel(COMING[row_id])
            hint.setObjectName("settingshint")
            hint.setToolTip(row.tip)
            self._slot(row_id).layout().addWidget(hint)
            self.parts[row_id] = {"hint": hint}
        elif row_id == "level":
            self._paint_level(keep=False)
        elif row_id == "updates":                     # S11: the one Updates choice (was *Update automatically*)
            offer = sc.Door(S.OFFER_AGAIN_NAME, tooltip=S.OFFER_AGAIN_TIP)
            offer.clicked.connect(lambda _c=False: self.offer_again())
            offer.setVisible(False)
            self._slot(row_id).layout().insertWidget(0, offer)
            self.parts[row_id] = {"offer": offer}
            self._paint_offer(self.facts.get("skipped", ""))
        elif row_id == "update_test_versions":        # BETA-CHANNEL: ↩ Back to <version>, after a test update only
            back = qpress.room(sc.Door(S.BACK_TO.format(version=""), tooltip=S.BACK_TIP.format(version="")))
            back.clicked.connect(lambda _c=False: self.go_back())
            back.setVisible(False)
            self._slot(row_id).layout().insertWidget(0, back)
            self.parts[row_id] = {"back": back}
            self._read_back()
        elif row_id == "logs":                          # a9.1: *Data folder* · *Logs*, the one way to either
            data = qpress.room(sc.Door(S.DATA_FOLDER, tooltip=S.DATA_FOLDER_TIP, name=S.DATA_FOLDER))
            data.clicked.connect(lambda _c=False: self.open_data_folder())
            logs = qpress.room(sc.Door(S.LOGS_OPEN, tooltip=S.LOGS_OPEN_TIP, name=S.LOGS_OPEN))
            logs.clicked.connect(lambda _c=False: self.open_logs())
            self._slot(row_id).layout().addWidget(data)
            self._slot(row_id).layout().addWidget(logs)
            self.parts[row_id] = {"data": data, "open": logs}
        elif row_id == "version":                       # a9.1: the version, copied (the data folder went to *Folders*)
            door = sc.Door(S.VERSION_COPY, tooltip=row.tip, name=f"{S.VERSION_COPY}: {_version()}")
            door.clicked.connect(lambda _c=False: self.copy_version())
            # UPDATE-SAYS: the last update check couldn't check — its words, its ? and *Check again* (hidden otherwise)
            failed = sc.StatusMark(False, S.UPDATE_CHECK_FAILED, name=row.label.format(version=_version()))
            why = AboutMark(S.HELP_MARK)
            again = qpress.room(sc.Door(S.UPDATE_CHECK_AGAIN, tooltip=S.UPDATE_CHECK_AGAIN_TIP))
            again.clicked.connect(lambda _c=False: self.check_updates_again())
            failed.setVisible(False)
            again.setVisible(False)
            slot = self._slot(row_id).layout()
            for part in (failed, why, again, door):
                slot.addWidget(part)
            self.parts[row_id] = {"copy": door, "failed": failed, "why": why, "again": again}
            self._paint_check(keep=False)
        elif row_id == "data_credits":
            door = qpress.room(sc.Door(S.CREDITS_VIEW, tooltip=row.tip, name=row.label))
            door.clicked.connect(lambda _c=False: self.open_credits())
            self._slot(row_id).layout().addWidget(door)
            view = self.page.row(row_id)
            licence = QLabel(view)
            licence.setObjectName("settingshelp")
            licence.setTextFormat(Qt.TextFormat.PlainText)
            licence.setWordWrap(True)
            licence.setVisible(False)
            view.layout().itemAt(0).layout().addWidget(licence)       # under the row's help: the words column
            self.parts[row_id] = {"open": door, "licence": licence}
            if self.facts.get("licence"):
                self._show_licence(self.facts["licence"])
        elif row_id in EXPORTS:
            door = qpress.room(sc.Door(S.EXPORT, tooltip=row.tip, name=row.label))
            door.clicked.connect(lambda _c=False, r=row_id: self.export(r))
            self._slot(row_id).layout().addWidget(door)
            self.parts[row_id] = {"export": door}
        elif row_id == "practice_ai":                              # --- A6: one Copy per AI app
            slot = self._slot(row_id).layout()
            copies = {}
            for app, name in S.PRACTICE_APPS.items():
                door = sc.Door(name, tooltip=S.PRACTICE_COPY_TIP.format(app=name), name=f"{row.label}: {name}")
                door.clicked.connect(lambda _c=False, a=app: self.copy_practice(a))
                slot.addWidget(door)
                copies[app] = door
            self.parts[row_id] = copies
            # A7: under the row's help, *Copy a starter message*; what leaves and how to start a round behind its ?
            # (Sonic: the row's words no longer than *Download covers*')
            import html
            from app.practice import STARTER
            view = self.page.row(row_id)
            box = view.layout()                  # the row's words column: its first layout (Piyo's logo, a label,
            words = next(box.itemAt(i).layout() for i in range(box.count())   # may stand before it: SETTINGS-PASS)
                         if box.itemAt(i).layout() is not None)
            starter = sc.Door(S.PRACTICE_STARTER, tooltip=S.PRACTICE_STARTER_TIP, name=S.PRACTICE_STARTER)
            starter.clicked.connect(lambda _c=False: self.copy_practice("starter"))
            from app.qt import help_card           # help cards (§6.4): the ? is a press now — Piyo's card
            then = help_card.help_mark("piyo", view)
            then.setAccessibleName(S.PRACTICE_HELP_NAME)
            then.setToolTip(S.PRACTICE_LEAVES + "<br><br>"
                            + html.escape(S.PRACTICE_THEN.format(starter=STARTER), quote=False).replace("\n", "<br>")
                            + S.PRACTICE_HELP_CLICK)
            line = QHBoxLayout()
            line.addWidget(starter)
            line.addSpacing(8)
            line.addWidget(then)
            line.addStretch(1)
            words.addSpacing(6)                                           # apart from the row's help line
            words.addLayout(line)
            # Kantan-B2 (AUDIT A4): under it, the last round — read on a worker as the row is built and on a language
            # change (`_read_piyo`); hidden until the read answers
            last = QLabel(view)
            last.setObjectName("settingshelp")
            last.setTextFormat(Qt.TextFormat.PlainText)
            last.setToolTip(S.PIYO_ROUND_TIP)
            last.setVisible(False)
            words.addWidget(last)
            self.parts["practice_then"] = {"then": then, "starter": starter, "round": last}
            self._read_piyo()
        elif row_id == "connect_tidy":                             # --- Kyou-SH2: *Tidy now*
            door = qpress.room(sc.Door(S.TIDY_NOW, tooltip=row.tip, name=row.label))
            door.clicked.connect(lambda _c=False: self.tidy_now())
            # Kyou-SH3 part 2: *Put back…* — an earlier tidy's Undo; off, with its tip, until a tidy is listed
            back = qpress.room(sc.Door(S.TIDY_PUT_BACK, tooltip=S.TIDY_PUT_BACK_NONE, name=S.TIDY_PUT_BACK_NAME))
            back.setEnabled(False)
            back.clicked.connect(lambda _c=False: self.put_back())
            self._slot(row_id).layout().addWidget(door)
            self._slot(row_id).layout().addWidget(back)
            self.parts[row_id] = {"tidy": door, "back": back}
            self._read_tidies()
        elif row_id == "connect_remake":                           # --- REMAKE: *Make my new cards again…*
            door = qpress.room(sc.Door(S.REMAKE_NOW, tooltip=row.tip, name=row.label))
            door.clicked.connect(lambda _c=False: self.remake_count())
            self._slot(row_id).layout().addWidget(door)
            self.parts[row_id] = {"remake": door}
        elif row_id == "card_sound_add":                           # --- AUDIO-FILL: *Add sound* + its count
            door = qpress.room(sc.Door(S.SOUND_ADD, tooltip=row.tip, name=row.label))
            door.clicked.connect(lambda _c=False: self.add_sound())
            count = QLabel()
            count.setObjectName("settingshint")
            count.setToolTip(S.SOUND_COUNT_TIP)
            count.setVisible(False)                                 # until the count is read (on a worker)
            self._slot(row_id).layout().addWidget(count)
            self._slot(row_id).layout().addWidget(door)
            self.parts[row_id] = {"add": door, "count": count}
            self._read_sound()
        elif row_id == "card_sound_remove_ai":                     # --- AUDIO-FILL: *Remove all AI audio…*
            door = qpress.room(sc.Door(S.SOUND_REMOVE, tooltip=row.tip, name=row.label))
            door.clicked.connect(lambda _c=False: self.remove_ai_count())
            self._slot(row_id).layout().addWidget(door)
            self.parts[row_id] = {"remove": door}
        elif row_id == "remove_downloaded_covers":                 # --- W3.2 L3
            door = qpress.room(sc.Door(S.COVERS_REMOVE, tooltip=row.tip, name=row.label))
            door.clicked.connect(lambda _c=False: self.remove_covers())
            self._slot(row_id).layout().addWidget(door)
            self.parts[row_id] = {"remove": door}                  # --- end W3.2 L3
        if row_id in self.lines and row_id != "level":
            self._words(row_id, self.lines[row_id], keep=False)
        if row.section in S.SECTION_WHY:                # S1: its slab is there now: its needs line as Anki has it
            self._paint_needs()

    # --- settings written, the language, the services' news ------------------------------------------------------ #
    def _written(self, keys):
        if not self._alive():
            return
        keys = set(keys)
        from app.services import automation
        if automation.moves_level(keys) or "exclude_single" in keys or keys & set(automation.CHOICE_KEYS):
            self._read_level()                # (WL-4: the choice's mode and number come with the level's read)
        if "skipped_version" in keys:
            self._read_skipped()
        if "update_check_enabled" in keys:
            self._paint_check()
        self._paint_level()                   # the page put the settings' band back: Automatic's shown again (S2)
        if "enable_junban" in keys:
            self._paint_needs()                # S1: Card order's needs line follows 順's switch
        if keys & {"enable_irodori", "card_sound_days"}:
            self._read_sound()                 # SETTINGS-PASS: *Add sound*'s line follows the AI voice and its days

    def _language(self, _language):
        self.facts.update(known=None, band=None, auto=False, previews=None, choice=None)
        self._read_known()
        self._level_moved(now=True)
        self._read_piyo()
        self._read_tidies()
        self._read_sound()
        self._read_speech()
        self._paint_setup()

    # --- *Hear auto-captions* dimmed while YT3's gate finds no speech model (YT3-ROW, Sonic 12-17) ---------------- #
    def _read_speech(self):
        """Asked on a worker as Settings shows and its language moves, once the look has found the YouTube module
        (before it, the look's answer asks: `_paint_speech`). The stored switch is never written."""
        if "modules.youtube_downloader" not in self.page._ctx():
            return
        language = self._speech_asked = self.page.language
        if self._speech_asking:
            return                                       # (the ask under way answers; another language's asks again)
        if self._speech_unasked is not None and time.monotonic() - self._speech_unasked < SPEECH_AGAIN_S:
            return                                       # (busy a moment ago: a show now would only find it busy)
        self._speech_asking = True
        self._run(read_speech, settings_service.thaw(self._settings()), language,
                  then=lambda token, lang=language: self._spoke(lang, token),
                  failed=lambda _info: self._spoke(language, SPEECH_UNASKED))

    def _spoke(self, language, token):
        self._speech_asking = False
        if language != self.page.language:
            self._read_speech()                          # the language moved meanwhile: asked for this one
            return
        self._speech_unasked = time.monotonic() if token == SPEECH_UNASKED else None
        if token != SPEECH_UNASKED:
            self._speech = (language, token)
        elif self._speech is None or self._speech[0] != language:
            self._speech = (language, None)              # couldn't be asked: this language's row as it was — lit,
                                                         # never the other language's answer, never a guess
        self._paint_speech()

    def _paint_speech(self):
        """The kept answer as the page's ctx tokens (`set_found`: the row greyed or lit only when one moved); none yet
        for this language: asked."""
        language = self.page.language
        if self._speech is None or self._speech[0] != language:
            if self._speech_asked != language:
                self._read_speech()
            return
        for token in catalog.SPEECH.values():
            self.page.set_found(token, token == self._speech[1])

    def _status(self, snap):
        connect = getattr(snap, "connect", None)
        if connect != self.facts["connect"]:
            self.facts["connect"] = connect

    def _automation(self, state):
        moved = False
        sync = getattr(state, "sync", None)
        if sync in ("synced", "anki-closed", "failed", "syncing") and self.facts.get("sync") != sync:
            self.facts["sync"] = sync
            self.facts["report"] = None                   # the newest word wins: this sync's over *Check*'s look
            moved = True
            if sync != "syncing":
                self._read_profile()                      # Anki opened, closed or on another profile since
        known = getattr(state, "known", None)
        told = known is not None and getattr(state, "language", None) == self.page.language
        if told:
            self._known_asked += 1                        # newer than a read still on its way (`_known`)
        counted = told and known != self.facts["known"]
        if counted:
            self.facts["known"] = known
            self._level_moved()                           # new known words: the readout's numbers move
        if moved or counted:
            self._paint_anki()
        if counted:
            self._paint_setup()                           # the route reads the count (S3), never Anki's state

    # --- the route (S3) ------------------------------------------------------------------------------------------- #
    def _paint_setup(self):
        """The route's answers read again (the known count moved, the language switched; a write's come through the
        page's `_refresh_visibility`): each stone repainted only when its own answer moved (S19)."""
        self.page._show_route()

    def _read_known(self):
        language = self.page.language
        self._known_asked += 1
        asked = self._known_asked
        self._run(read_known, getattr(self.services, "automation", None), language,
                  then=lambda answer, lang=language: self._known(lang, answer, asked))

    def _known(self, language, answer, asked):
        if language != self.page.language:
            return
        known, sync = answer
        if asked != self._known_asked:          # KNOWN-STALE: the automation told a count since this read was asked
            known = self.facts["known"]
        self.facts["known"] = known
        if sync is not None and self.facts.get("sync") is None and self.facts.get("report") is None:
            self.facts["sync"] = sync
            self._paint_anki()
        self._paint_setup()

    # --- Piyo's last round (Kantan-B2, AUDIT A4) ------------------------------------------------------------------- #
    def eventFilter(self, obj, event):
        """Settings shown, or its window back in front while it shows (a round played in the AI meanwhile): Piyo's
        last round read again (the same worker read; the row repaints only if its words moved)."""
        kind = event.type()
        if obj is self.parts.get("anki_profile", {}).get("mark"):
            if kind == QEvent.Type.Show:
                self._read_profile()
            return False                                 # (its window's activation is heard below, once)
        if kind == QEvent.Type.Show and obj is self.page:
            self._read_piyo()
            self._read_hato_update()
            self._read_speech()                          # YT3-ROW: a speech model installed meanwhile lights the row
            if self._level["stale"]:
                self._read_level()                       # BRIDGE-2: the library moved while Settings was out of sight
        elif kind == QEvent.Type.WindowActivate and self._alive() and self.page.isVisible():
            self._read_piyo()
            self._read_profile()                         # ANKI-PROFILE: back from Anki's File › Switch Profile
        return False

    def _hear_window(self):
        if self._piyo_window is None and self.page.window() is not self.page:
            self._piyo_window = self.page.window()
            self._piyo_window.installEventFilter(self)     # (its activation: back from the AI app, from Anki)

    # --- ANKI-PROFILE: the profile the cards go to ------------------------------------------------------------------ #
    def _read_profile(self):
        """Anki asked which profile is open, on a worker, only while the row is on screen (its fold open)."""
        if "anki_profile" not in self.parts or not self.parts["anki_profile"]["mark"].isVisible():
            return
        self._hear_window()
        self._profile_look += 1                           # a slower look, or one from before a press, is dropped
        if self._profile_busy:
            return                                        # (one at a time: asked again when it answers)
        self._profile_busy, look = True, self._profile_look

        def done(answer):
            self._profile_busy = False
            if look == self._profile_look:
                self._profile(answer)
            else:
                self._read_profile()
        self._run(read_profile, self._settings(), then=done, failed=lambda _i: setattr(self, "_profile_busy", False))

    def _profile(self, answer):
        if (self.facts.get("profile") or (None, None)) != answer:     # nothing moved: nothing painted (S19)
            self.facts["profile"] = answer
            self._paint_profile()

    def _paint_profile(self):
        parts = self.parts.get("anki_profile")
        if parts is None:
            return
        from app.qt import needs, strings
        mine, open_now = self.facts.get("profile") or (None, None)
        other = open_now if open_now != mine else None         # (none chosen yet: the open one, on this press only)
        lit, words = bool(mine and open_now == mine), needs.profile_short(mine) if mine else S.PROFILE_NONE
        if parts["mark"].value() != lit or parts["mark"].words() != words:
            parts["mark"].set_value(lit, words)
        tip = (S.PROFILE_NONE_TIP if not mine else S.PROFILE_WAITS_TIP if other else S.PROFILE_OPEN_TIP if lit
               else S.PROFILE_CLOSED_TIP)
        parts["mark"].setToolTip(tip.format(name=mine, open=other))
        if other:
            text, tip = needs.profile_words(*strings.NEEDS_ACTIONS["use_profile"], other)
            parts["use"].setText(text)
            parts["use"].setToolTip(tip)
            parts["use"].setAccessibleName(strings.NEEDS_ACTIONS["use_profile"][0].format(name=other))
        parts["use"].setVisible(bool(other))

    def use_profile(self):
        """*Use “B” from now on* (*Needs you*'s press, `setup.use_profile`): only while B is still open in Anki."""
        from app.connect import setup
        from app.qt import needs
        _mine, name = self.facts.get("profile") or (None, None)
        if not name:
            return None

        def done(got):
            needs.say_profile(self.shell, got, lambda text: self.say(text, "anki_profile"))
            if got:
                self._profile_look += 1                   # a look from before the press never paints over its answer
                self._profile((got.get("profile"), got.get("open")))
        return self._press("anki_profile", "use", setup.use_profile, settings_service.thaw(self._settings()),
                           self.page.language, name, then=done,
                           failed=lambda _info: done(None))

    def _read_piyo(self):
        if "round" not in self.parts.get("practice_then", {}):
            return                                        # (its row not built yet: read when it is)
        self._hear_window()
        language = self.page.language
        self._run(read_piyo, language, then=lambda answer, lang=language: self._piyo(lang, answer))

    def _piyo(self, language, answer):
        line = self.parts.get("practice_then", {}).get("round")
        if line is None or language != self.page.language:
            return
        from app import practice_rounds
        from app.services import causes
        if answer is None:
            text = S.PIYO_NO_ROUND if practice_rounds.keeps(self._settings()) else S.PIYO_NOT_KEPT
        else:
            when, n = answer
            date = causes.when(when.timestamp())                  # the window's one time rule
            text = S.PIYO_LAST_ROUND_ONE.format(date=date) if n == 1 else S.PIYO_LAST_ROUND.format(date=date, n=n)
        if line.text() != text:
            line.setText(text)
        if line.isHidden():
            line.show()

    # --- the level ------------------------------------------------------------------------------------------------- #
    def _first_level_read(self):
        """The level's first read: at once — unless the page is still building, the reference tables aren't decoded yet
        (`token_index.preview_prepared`: Settings opened in the window's first seconds, before the chores' warm-up)
        and the page was opened at a section that shows no level row: then at the build's end (SETTINGS-OPEN 2: the
        read's decode held Python's lock 160–270 ms in one go, a stall of the build's slices)."""
        page = self.page
        from app import token_index
        level_sections = {catalog.ROW[row_id].section for row_id in LEVEL_ROWS}
        if (page.built or token_index.preview_prepared(page.language)
                or page.revealed_section() in level_sections | {None}):
            self._read_level()
            return
        self._level["held"] = True
        page.ready.connect(self._level_after_build)

    def _level_after_build(self):
        self.page.ready.disconnect(self._level_after_build)
        self._level["held"] = False
        if not self._level["asked"]:
            self._read_level()

    def _level_moved(self, settled=False, now=False):
        """BRIDGE-2: something the level's numbers are read from moved — the token store (the indexer), the word lists
        (`_words_marked`, a sync's new known words), the band a Generate remembers (`_generated`), the language. They
        never read the library's order: a move is none of these. While Settings shows: read `LEVEL_AFTER_MS` after the
        first news (`now`: at once), one read for news that come together, one at most per window through a stream;
        out of sight: only marked stale — read once when Settings shows next."""
        if not (self._alive() and self.page.isVisible()):
            self._level["stale"] = True
        elif settled or now:
            self._read_level()
        elif not self._moved.isActive():
            self._moved.start()

    def _words_marked(self, language):
        if language == self.page.language:
            self._level_moved()

    def _generated(self, state):
        """A Generate's end (the shell's own rule, `ShellWindow._show_generate`): the band it remembers for Automatic
        (`record_auto_band`) may have moved."""
        before, self._generating = self._generating, state
        busy = ("queued", "running", "cancelling")
        if before is not None and getattr(before, "state", None) in busy and getattr(state, "state", None) not in busy:
            self._level_moved()

    def _read_level(self):
        """The level (S2) and every band's numbers, read on a worker — one at a time, once more if asked meanwhile."""
        level = self._level
        level["stale"] = False
        self._moved.stop()                                 # (a read now covers every view before it)
        if level["busy"]:
            level["again"] = True
            return
        level["busy"], level["again"] = True, False
        level["asked"] += 1
        asked, language = level["asked"], self.page.language
        self._run(read_level, self._settings(), language,
                  then=lambda answer: self._levelled(asked, language, answer),
                  failed=lambda _info: self._levelled(asked, language, None))

    def _levelled(self, asked, language, answer):
        level = self._level
        level["busy"] = False
        if level["again"]:
            self._read_level()
            return                                         # a newer read is on its way: only its numbers are shown
        if answer is None or language != self.page.language or asked != level["asked"]:
            return
        band, auto, previews, choice = (tuple(answer) + (None,))[:4]
        self.facts.update(band=band, auto=bool(auto), previews=previews, choice=choice)
        self._paint_level()

    def _paint_level(self, keep=True):
        view = self.page.row("level")
        if view is None or not view.controls:
            return
        slider = view.controls[0]
        settings = self._settings()
        if catalog.value_of(settings, "logic.selection.auto") and self.facts["auto"] and self.facts["band"]:
            band = self.facts["band"]
            if slider.value() != band:
                slider.blockSignals(True)                  # shown, never written (S2): no change goes out
                try:
                    slider.set_value(band)
                except (ValueError, TypeError) as e:
                    applog.log("settings", f"level: {e}")
                finally:
                    slider.blockSignals(False)
        choice = self._choice()
        line = readout((self.facts["previews"] or {}).get(slider.value()), choice)
        show = getattr(slider, "set_previews", None)    # S5: Level's own control draws the numbers and the box
        if show is not None:
            show(self.facts["previews"], choice[0] == "freq", self._level["asked"] > 0 and not self._level["busy"])
            if choice[0] == "freq":
                line = ""                                # (said once, in its box)
        if choice[0] != "freq":               # WL-4 (§ 3.2): *Change ›* goes to the choice's own sub-row
            line = f'{html.escape(line)}{S.SEP}<a href="change">{html.escape(S.READOUT_CHANGE)}</a>'
            if not getattr(view, "change_wired", False):
                view.help.linkActivated.connect(lambda _href: self._change_choice())
                view.change_wired = True
        self._words("level", line, keep=keep)

    def _choice(self):
        """What picks the words, as the page shows it now (WL-4): the level read's `automation.choice`, its mode put
        right at once when a write moved the choice before the read came back (its number then follows the read)."""
        settings, language = self._settings(), self.page.language
        mode = catalog.chosen(settings, language, self.page._ctx())
        read = self.facts.get("choice") or ("freq", None)
        if mode == read[0]:
            return read
        return mode, (catalog.value(catalog.ROW["target_coverage"], settings, language) if mode == "coverage" else None)

    def _change_choice(self):
        """*Change ›* on the level's readout: the sub-row of what picks the words, revealed (WL-4)."""
        mode = catalog.chosen(self._settings(), self.page.language, self.page._ctx())
        if mode != "freq":
            self.page.reveal("word_list" if mode == "list" else "target_coverage")

    # --- Anki, hato ------------------------------------------------------------------------------------------------ #
    def _anki_known(self):
        return self.facts.get("report") is not None or self.facts.get("sync") is not None or self._checking

    def _anki_now(self):
        if self._checking:
            return False, "checking"
        return connection(self.facts.get("report"), self.facts.get("sync"))

    def _paint_anki(self):
        self._paint_needs()
        parts = self.parts.get("anki_connection", {})
        mark = parts.get("mark")
        if mark is None:
            return
        lit, key = self._anki_now()
        if mark.value() != lit or mark.words() != S.ANKI_WORDS[key]:
            mark.set_value(lit, S.ANKI_WORDS[key])
        steps, watch = parts.get("steps"), parts.get("watch")
        if steps is not None and key != "checking":       # while a Check runs the row keeps its steps: no jump
            shown = key in ("no_addon", "unsure")
            if shown:
                steps.set_unsure(key == "unsure")
            if key == "connected":
                addon_steps.answered()                    # an install's done line goes: AnkiConnect is in
            steps.want(shown)                             # an install under way keeps it on screen (Anki closed)
        if watch is not None and key != "checking":
            report = self.facts.get("report") or {}
            # a sync's "closed" took no process look: as none seen, so an Anki opened without AnkiConnect is noticed
            watch.arm(key in ("closed", "no_addon", "unsure"), report.get("running", False))

    def _paint_needs(self):
        """S1: each why-section's needs line from Anki's answer as the Connection row has it (no read of its own);
        kept as it is while an answer is on its way (a Check, a sync: no jump), and repainted only when its words change
        (S19) — the page held in place once for all of them; a slab not shown yet (mid-build) just takes its line."""
        anki = self._anki_now()[1] if self._anki_known() else None
        if anki in KEEP_NEEDS:
            return
        settings = self._settings()
        changed = []
        for section_id in S.SECTION_WHY:
            slab = self.page.slabs.get(section_id)
            need = section_needs(section_id, anki, settings)
            if slab is not None and slab.needs_now != need:
                changed.append((slab, need))
        shown = [(slab, need) for slab, need in changed if not slab.isHidden()]
        for slab, need in changed:
            if slab.isHidden():
                slab.set_needs(need, where(need[1]) if need else "")
        if shown:
            with self.page._keeping(self.page._last):
                for slab, need in shown:
                    slab.set_needs(need, where(need[1]) if need else "")

    def _anki_url(self):
        from app import anki_connect
        return anki_connect.address(settings_service.thaw(self._settings()))

    def check(self):
        """*Check*: the status service refreshed, and AnkiConnect asked once on a worker (its word shown when it comes)."""
        status = getattr(self.services, "status", None)
        if status is not None and hasattr(status, "refresh_soon"):
            status.refresh_soon()
        if self._checking:
            return
        self._checking = True
        self._paint_anki()
        self._run(probe_anki, self._settings(), then=self._checked, failed=lambda _info: self._checked(None))

    def _checked(self, report):
        self._checking = False
        self._read_profile()
        self.facts["report"] = report if report is not None else {"ok": False}
        self._paint_anki()

    def _hato(self, version):
        changed = self.facts.get("hato") != version
        self.facts["hato"] = version
        if changed:
            self.moved.emit("hato")
            self.facts.pop("hato_update", None)     # Hato-UP: a word read for another version is never shown
            self._read_hato_update()
        mark = self.parts.get("hato", {}).get("mark")
        if mark is None:
            return
        word, latest = (self.facts.get("hato_update") or (None, None)) if version else (None, None)
        if word in S.HATO_UPDATE_WORDS:
            words = S.HATO_UPDATE_WORDS[word].format(version=version, latest=latest)
            tip = S.HATO_UPDATE_TIPS[word].format(latest=latest)
        else:
            words = S.HATO_NOT_FOUND if version is None else (S.INSTALLED.format(version=version) if version
                                                               else S.INSTALLED_PLAIN)
            tip = self.parts["hato"]["tip"]
        if mark.toolTip() != tip:
            mark.setToolTip(tip)
        if mark.value() != (version is not None) or mark.words() != words:
            mark.set_value(version is not None, words)
        find = self.parts["hato"]["find"]
        if find.isHidden() == (version is None):
            find.setVisible(version is None)

    def _read_hato_update(self):
        """Hato-UP: the daily update's word for the hato shown, read on a worker — as its version arrives and each time
        Settings shows (a window left open for days: hato updated meanwhile)."""
        version = self.facts.get("hato")
        if version:
            self._run(read_hato_update, version, then=lambda answer, shown=version: self._hato_update(shown, answer))

    def _hato_update(self, version, answer):
        """The word read for `version`, painted beside it — dropped when the row shows another version by now."""
        if version != self.facts.get("hato"):
            return
        self.facts["hato_update"] = tuple(answer) if answer else (None, None)
        self._hato(version)

    def _ukai_changed(self, _none=None):
        if self._alive():
            self._read_ukai()

    def _read_ukai(self):
        """Ukai's pairing as the window keeps it (`ShellWindow.ukai_pairing`, built only while the door's Ukai class is
        on), read on a worker (its first read is the file), painted on the row."""
        pairing = getattr(self.shell, "ukai_pairing", None)
        if "ukai" not in self.parts:
            return
        if pairing is None:
            self._ukai(None)
        else:
            self._run(lambda: (pairing.paired(), _ukai_waits()), then=lambda got: self._ukai(*got))

    def _ukai(self, paired, waits=0):
        if self.facts.get("ukai") != (paired, waits):
            self.facts["ukai"] = (paired, waits)
            self.moved.emit("ukai")
        part = self.parts.get("ukai")
        if part is None:
            return
        version = (paired or {}).get("version")
        words = ((S.UKAI_PAIRED.format(version=version) if version else S.UKAI_PAIRED_PLAIN) if paired
                 else S.UKAI_NOT_PAIRED)
        if waits:                       # UKAI-S4: what waits for Ukai to record (Connect's Netflix / Disney+ jobs)
            words = (S.UKAI_WAITS_ONE if waits == 1 else S.UKAI_WAITS).format(words=words, n=waits)
        if part["mark"].value() != bool(paired) or part["mark"].words() != words:
            part["mark"].set_value(bool(paired), words)
        if part["forget"].isHidden() == bool(paired):
            part["forget"].setVisible(bool(paired))
        told = getattr(self.page, "set_ukai_paired", None)     # its sub-rows: only while paired (UKAI-TIDY Q3)
        if told is not None:
            told(bool(paired))

    def forget_ukai(self):
        """*Forget Ukai*: the pairing let go on a worker (`Pairing.forget`: the next call from Ukai is refused at once);
        the bar says so — and says so when its file couldn't be removed (unpaired until Surasura closes)."""
        pairing = getattr(self.shell, "ukai_pairing", None)
        if pairing is None:
            return

        def forget():                   # then the door stops listening for Ukai (UKAI-SETUP): no pairing left
            pairing.forget()
            _want_ukai(self.shell, False)
        self._press("ukai", "forget", forget, then=lambda _answer: self.say(S.UKAI_FORGOTTEN, "ukai"),
                    failed=lambda info: self.say(S.UKAI_FORGET_STUCK.format(why=info[0]), "ukai"))

    # --- Piyo on the phone (`app/piyo_phone/service.py`, kept by the window: `shell.start_phone`) --------------------- #
    def _phone_changed(self, _none=None):
        if self._alive():
            self._read_phone()

    def _read_phone(self):
        phone = getattr(self.shell, "piyo_phone", None)
        if phone is not None and "piyo_phone_link" in self.parts:
            self._run(phone.state, then=self._phone)

    def _phone(self, state):
        """How the phone's listener stands, on its row and on the card while that is open: a phone just linked closes
        the card, and the bar names it."""
        part, n = self.parts["piyo_phone_link"], len(state["phones"])
        words = S.PHONE_NONE if not n else S.PHONE_ONE if n == 1 else S.PHONE_MANY.format(n=n)
        if state["fault"]:
            words = S.PHONE_FAILED.format(why=state["fault"])
        elif state["away"]:
            words = S.PHONE_AWAY.format(linked=words)
        part["mark"].set_value(state["on"] and n > 0, words)
        if self.phone_card is not None:
            linked = [phone for phone in state["phones"] if phone["id"] not in self.phone_card.unlinks]
            if linked:
                self.phone_card.close()
                self.say(S.PHONE_NOW_LINKED.format(name=linked[-1]["name"]), "piyo_phone_link")
            else:
                self.phone_card.show_phones(state["phones"])
                self._new_code()

    def link_phone(self):
        """*Link a phone…*: the code worked out on a worker, then the card."""
        phone = getattr(self.shell, "piyo_phone", None)
        if phone is None or self.phone_card is not None:
            return
        self._press("piyo_phone_link", "link", read_invitation, phone, then=self._open_phone_card,
                    failed=lambda info: self.say(S.PHONE_FAILED.format(why=info[0]), "piyo_phone_link"))

    def _open_phone_card(self, got):
        if self.phone_card is not None:
            return
        shown, state = got
        if isinstance(shown, str):                      # no phone could use a code now: why, in words
            self.say(shown, "piyo_phone_link")
            return
        from app.qt.phone_card import PhoneCard
        phone = self.shell.piyo_phone

        def closed():
            self.phone_card = None
            bridge.run_in_worker(phone.end_invitation, tier=window_idle.T2)
        self.phone_card = PhoneCard(self.page.window(), self._new_code, self._unlink_phone, on_close=closed)
        self.phone_card.show_phones(state["phones"])
        self.phone_card.show_link(*shown)
        self.phone_card.open()

    def _new_code(self):
        """The code open now, or another one when it was used or ran out, shown on the open card."""
        def show(got):
            if self.phone_card is None:                 # (closed meanwhile: that code goes too)
                bridge.run_in_worker(self.shell.piyo_phone.end_invitation, tier=window_idle.T2)
            elif isinstance(got[0], str):
                self.phone_card.close()
                self.say(got[0], "piyo_phone_link")
            else:
                self.phone_card.show_link(*got[0])
        self._run(read_invitation, self.shell.piyo_phone, then=show)

    def _unlink_phone(self, phone, button):
        def failed(info):
            if self._alive():
                self.say(S.PHONE_UNLINK_FAILED.format(name=phone["name"], why=info[0]), "piyo_phone_link")
        button.setEnabled(False)                        # (the list is drawn again once it is out: `phone_changed`)
        bridge.run_in_worker(self.shell.piyo_phone.unlink, phone["id"], failed=failed, tier=window_idle.T1)

    def _ukai_browsers(self, found):
        """The browsers the look found: their buttons shown, the steps behind the row's ? for the first."""
        part = self.parts.get("ukai_setup")
        if part is None:
            return
        part["found"] = list(found)
        here = {browser for browser, _program in found}
        for browser in S.UKAI_BROWSERS:
            if part[browser].isHidden() == (browser in here):
                part[browser].setVisible(browser in here)
        view = self.page.row("ukai_setup")
        if view is not None:
            view.set_words(view.label.text(), ukai_steps([b for b, _p in found]))

    def ukai_browser(self, browser):
        """A browser's button: Ukai's folder made ready and the browser started on a worker (`ukai_setup.open_browser`);
        its extensions page's address copied (no program can open that page for it) and the bar says paste it."""
        from app.services import ukai_setup
        part = self.parts.get("ukai_setup") or {}
        name = S.UKAI_BROWSERS[browser]

        def started(got):
            QApplication.clipboard().setText(got[1])
            self.say(S.UKAI_PAGE_COPIED.format(page=got[1], browser=name), "ukai_setup")
        def start(*args):               # the learner chose Ukai: the door listens for it now (UKAI-SETUP)
            got = ukai_setup.open_browser(*args)
            _want_ukai(self.shell, True)
            return got
        self._press("ukai_setup", browser, start, browser, part.get("found"), then=started,
                    failed=lambda info: self.say(S.UKAI_SETUP_FAILED.format(why=info[0]), "ukai_setup"),
                    key=f"settings:ukai_setup:{browser}")

    def ukai_folder(self):
        """*⎘ Folder*: Ukai's folder made ready and shown in Explorer on a worker (`ukai_setup.open_folder`); its path
        copied for *Load unpacked*."""
        from app.services import ukai_setup

        def shown(path):
            QApplication.clipboard().setText(path)
            self.say(S.UKAI_FOLDER_COPIED, "ukai_setup")
        def show():
            got = ukai_setup.open_folder()
            _want_ukai(self.shell, True)
            return got
        self._press("ukai_setup", "folder", show, then=shown,
                    failed=lambda info: self.say(S.UKAI_SETUP_FAILED.format(why=info[0]), "ukai_setup"),
                    key="settings:ukai_setup:folder")

    def find_hato(self):
        """*Find hato…*: hato's folder picked (the system's dialog; never while a press of it is live), `open_hato` on a
        worker, then — hato started — its entry looked at every `CONNECT_EVERY_S` (one file read on a worker each, so
        the quit never waits on a long one) until it names hato or `CONNECT_WAIT_S` pass; the button's arc turns
        throughout (*Opening hato so it can connect…* once it waits). The bar says how it went; found: the row says
        its version and hato's rows show (`set_found`)."""
        if qpress.live(self.shell, "settings:hato"):
            return
        folder = self.pick_hato_folder()
        if not folder or not self._alive():
            return
        p = qpress.begin(self.parts["hato"]["find"], "settings:hato", busy=S.FIND_HATO_BUSY, win=self.shell)
        if p is None:
            return
        self._finding = p
        self._hato_run(open_hato, os.path.normpath(folder), settings_service.thaw(self._settings()),
                       then=self._hato_opened)

    def pick_hato_folder(self):
        return QFileDialog.getExistingDirectory(self.page, S.FIND_HATO_TITLE, "")

    def _hato_opened(self, answer):
        place, now = answer
        if now is not None:
            self._hato_done(now)
            return
        from app.services import tools_found
        self._hato_follow = (place, time.monotonic() + tools_found.CONNECT_WAIT_S)
        self._hato_next()

    def _hato_next(self):
        from PyQt6.QtCore import QTimer
        from app.services import tools_found
        QTimer.singleShot(round(tools_found.CONNECT_EVERY_S * 1000), self._hato_look)

    def _hato_look(self):
        if not self._alive():
            qpress.end(self._finding, self.shell)           # the page gone mid-follow: its press ends too
            return
        self._hato_run(hato_seen, self._hato_follow[0], then=self._hato_looked)

    def _hato_run(self, fn, *args, then):
        """`_run` for *Find hato…*'s steps: the page gone when a step answers, its press ends there (`_run` would drop
        the answer and leave the press live); a step that fails ends it failed, said in the bar."""
        def done(answer):
            if self._alive():
                then(answer)
            else:
                qpress.end(self._finding, self.shell)

        def fault(info):
            applog.log("settings", f"Find hato: {info[1]}")
            if self._alive():
                self._hato_failed(info)
            else:
                qpress.end(self._finding, self.shell, failed=True)
        return bridge.run_in_worker(fn, *args, then=done, failed=fault)

    def _hato_looked(self, seen):
        from app.services import tools_found
        if seen is not None and seen.why is None:
            self._hato_done(seen)
        elif time.monotonic() < self._hato_follow[1]:
            self._hato_next()
        else:                                           # time's up: another copy's entry counts, as found
            self._hato_done(seen if seen is not None else tools_found.Connected(None, tools_found.NO_ANSWER))

    def _hato_failed(self, info):
        qpress.end(self._finding, self.shell, failed=True, why=info[0] if info else None)
        self.say(S.HATO_FIND_FAILED)

    def _hato_done(self, answer):
        version, why = answer
        qpress.end(self._finding, self.shell, failed=version is None)
        if version is None:
            self.say(S.HATO_NOT_CONNECTED[why])
            return
        self._hato(version)
        self.page.set_found("hato_found", True)
        if why is not None:
            self.say(S.HATO_NOT_CONNECTED[why])
        else:
            self.say(S.HATO_CONNECTED.format(version=version) if version else S.HATO_CONNECTED_PLAIN)

    # --- App ------------------------------------------------------------------------------------------------------- #
    def _text_size(self, size):
        """*Text size*: while `LIVE_TEXT_SIZE` is off (the signed ruling: a live switch with the page alive took ~0.8 s,
        over G1.2-21's ~300 ms) the page saves it and *Restart now to apply?* is asked (`_ask_restart`) -> False. On:
        the shell's own (it saves through the service and applies it), then the page restyled -> True; no such method:
        as off."""
        if not LIVE_TEXT_SIZE:
            self._ask_restart(size)
            return False
        apply = getattr(self.shell, "set_text_size", None)
        if apply is not None:
            apply(size)
        else:
            look = getattr(self.shell, "set_look", None)
            if look is None:
                self.say(strings.RESTART_TO_APPLY)        # the bar's (a page alone has none: the line never moves it)
                return False
            look(text_size=size)
        self.page.restyle()
        return True

    def _ask_restart(self, size):
        """Laptop fixes row 15 (Sonic: "having it ask and then if they select yes to restart it would auto restart"):
        *Restart now to apply?* over the window (`confirm.ask`: Esc, Back, a click outside are *Later*). *Restart now*:
        the shell's `restart` — the page's save is queued already and the quit writes it; the window state (size,
        place, the Settings tab) is saved by the close and read by the next start. *Later*, or a shell with no
        `restart` (a page alone): *Restart to apply* in the bar, as before. The size the window shows now chosen
        again: nothing to apply, nothing asked. While a Generate runs (or when one starts before the answer) nothing
        restarts: the quit would stop it and nothing starts it again (B2-3) — the bar says to restart once it ends."""
        if size == style.current()[1]:
            return
        restart = getattr(self.shell, "restart", None)
        if restart is None:
            self.say(strings.RESTART_TO_APPLY)
            return
        generating = getattr(self.shell, "generating", lambda: False)
        if generating():
            self.say(S.TEXT_SIZE_AFTER_GENERATE)
            return

        def answered(yes):
            self.asking = None
            if yes and generating():
                self.say(S.TEXT_SIZE_AFTER_GENERATE)
            elif yes:
                restart()
            else:
                self.say(strings.RESTART_TO_APPLY)
        label = S.OPTION_TIPS["text_size"].get(size, size)     # the full name (the chips say S · M · L, r7)
        self.asking = confirm.ask(self.page, S.TEXT_SIZE_RESTART_ASK, S.TEXT_SIZE_RESTART_BODY.format(size=label),
                                  S.TEXT_SIZE_RESTART_YES, S.TEXT_SIZE_RESTART_YES_TIP, no=S.TEXT_SIZE_RESTART_NO,
                                  no_tip=S.TEXT_SIZE_RESTART_NO_TIP, on_answer=answered)

    def _motion(self, value):
        """*Motion*: set on the motion clock at once (in the window: a page alone leaves the app's clock be); the page
        saves it -> False."""
        if self.shell is not None:
            motion.clock().mode.set_setting(value)
        return False

    def _read_skipped(self):
        updates = getattr(self.services, "updates", None)
        if updates is None or not hasattr(updates, "skipped"):
            return
        self._run(read_skipped, updates, then=self._paint_offer)

    def _paint_offer(self, version):
        self.facts["skipped"] = version or ""
        offer = self.parts.get("updates", {}).get("offer")
        if offer is None:
            return
        text = S.OFFER_AGAIN.format(version=version) if version else S.OFFER_AGAIN_NAME
        if offer.text() != text:
            offer.setText(text)
        if offer.isHidden() == bool(version):
            with self.page._keeping(self.page._last):
                offer.setVisible(bool(version))

    def _read_back(self):
        updates = getattr(self.services, "updates", None)
        if updates is None or not hasattr(updates, "back_version"):
            return
        self._run(read_back, updates, then=self._paint_back)

    def _paint_back(self, version):
        """The 🧪 row's *↩ Back to <version>*: shown while the update service names a way back (read once a page, when
        the row is built: it changes only across an update, which restarts the app)."""
        self.facts["back"] = version or ""
        back = self.parts.get("update_test_versions", {}).get("back")
        if back is None:
            return
        text = S.BACK_TO.format(version=version or "")
        if version and back.text() != text:
            back.setText(text)
            back.setAccessibleName(text)
            back.setToolTip(S.BACK_TIP.format(version=version))
        if back.isHidden() == bool(version):
            with self.page._keeping(self.page._last):
                back.setVisible(bool(version))

    def go_back(self):
        """↩ Back pressed: the update service's `go_back` on the press's worker; its progress is the update's own
        (the bar's mark and the sheet)."""
        updates = getattr(self.services, "updates", None)
        if updates is None or not hasattr(updates, "go_back"):
            return
        self._press("update_test_versions", "back", updates.go_back, then=self._went_back,
                    key="settings:update-back")

    def _went_back(self, started):
        if not started:
            self.say(S.BACK_NOT_NOW, "update_test_versions")

    def _update_changed(self, state):
        if not self._alive():
            return
        self.facts["update_state"] = state
        self._read_skipped()
        self._paint_check()

    def _paint_check(self, keep=True):
        """The version row's *Couldn't check for updates*, its ? and *Check again*: shown while the last check couldn't
        check and *Check for updates* is on; only what changed is redone (S19)."""
        parts = self.parts.get("version")
        if not parts:
            return
        failed = getattr(self.facts.get("update_state"), "check_failed", None)
        show = failed is not None and settings_manager.update_check_on(self._settings())
        line = ""
        if show:
            line = S.UPDATE_CHECK_WHY.get(failed.why, S.UPDATE_CHECK_WHY["error"]).format(at=_clock(failed.at))
            if failed.reset:
                line += S.UPDATE_CHECK_WHY_RESET.format(reset=_clock(failed.reset))
        changing = [w for w in (parts["failed"], parts["again"]) if w.isHidden() == show]
        if not changing and parts["why"].toolTip() == line:
            return
        if keep:
            with self.page._keeping(self.page._last):
                self._show_check(parts, changing, show, line)
        else:
            self._show_check(parts, changing, show, line)

    @staticmethod
    def _show_check(parts, changing, show, line):
        parts["why"].set_about(S.UPDATE_CHECK_WHY_NAME, line)
        for widget in changing:
            widget.setVisible(show)

    def check_updates_again(self):
        """*Check again* (UPDATE-SAYS): the update check on a worker, the press's arc turning until it answers — a
        release found opens the update's sheet (the usual offer), else the bar says how it went."""
        updates = getattr(self.services, "updates", None)
        if updates is None or not hasattr(updates, "check_again"):
            return
        self._press("version", "again", updates.check_again, then=self._checked_again, key="settings:update-check")

    def _checked_again(self, outcome):
        opener = getattr(self.shell, "open_update_sheet", None)
        if outcome == "found" and opener is not None:
            opener()
            return
        line = S.UPDATE_CHECK_LINES.get(outcome)
        if line:
            self.say(line, "version")

    def offer_again(self):
        updates = getattr(self.services, "updates", None)
        if updates is None:
            return
        self._paint_offer("")
        self._run(updates.offer_again)

    def copy_practice(self, app):
        """*Practise with your AI*: `app`'s whole setup on the clipboard (app/cli/mcp_server.setup_text: one sentence to
        paste to the AI and the exact line, this install's path in it), or for "starter" the first message to send
        once it's added (mcp_server.STARTER). The press shows *Copied* at once, back to its name two seconds later; the
        line in the bar says where to paste it. Writes nothing anywhere else."""
        from PyQt6 import sip
        from PyQt6.QtCore import QTimer
        from PyQt6.QtWidgets import QApplication
        from app.cli import mcp_server
        if app == "starter":
            QApplication.clipboard().setText(mcp_server.STARTER)          # app/practice.STARTER
            name, said = S.PRACTICE_STARTER, S.PRACTICE_STARTER_COPIED_LINE
            door = self.parts.get("practice_then", {}).get("starter")
        else:
            QApplication.clipboard().setText(mcp_server.setup_text(app))
            name = S.PRACTICE_APPS[app]
            said = S.PRACTICE_COPIED_LINE.format(app=name)
            door = self.parts.get("practice_ai", {}).get(app)
        if door is not None:
            door.setText(S.PRACTICE_COPIED)
            self._copies[app] = press = self._copies.get(app, 0) + 1      # a second press restarts the two seconds

            def back():
                if not sip.isdeleted(door) and self._copies.get(app) == press:
                    door.setText(name)
            QTimer.singleShot(2000, back)
        self.say(said, "practice_ai")

    def open_logs(self):
        """*Folders* › *Logs*: its folder found and opened on a worker (`press.open`), the door's arc turning by."""
        qpress.open(self.shell, logs_folder, control=self.parts.get("logs", {}).get("open"), key="settings:logs")

    def open_data_folder(self):
        language = self.page.language
        qpress.open(self.shell, lambda: data_folder(language), control=self.parts.get("logs", {}).get("data"),
                    key="settings:data_folder")

    def copy_version(self):
        """*Version*'s *Copy* (a9.1): the version on the clipboard; the press shows *Copied* at once, back to its name
        two seconds later (as *Practise with your AI*'s), and the bar says it. Writes nothing anywhere else."""
        from PyQt6 import sip
        from PyQt6.QtCore import QTimer
        from PyQt6.QtWidgets import QApplication
        version = _version()
        QApplication.clipboard().setText(version)
        door = self.parts.get("version", {}).get("copy")
        if door is not None:
            door.setText(S.VERSION_COPIED)
            self._copies["version"] = press = self._copies.get("version", 0) + 1

            def back():
                if not sip.isdeleted(door) and self._copies.get("version") == press:
                    door.setText(S.VERSION_COPY)
            QTimer.singleShot(2000, back)
        self.say(S.VERSION_COPIED_LINE.format(version=version), "version")

    def _show_licence(self, line):
        self.facts["licence"] = line or ""
        label = self.parts.get("data_credits", {}).get("licence")
        if label is None or label.text() == (line or ""):
            return
        with self.page._keeping(self.page._last):
            label.setText(line or "")
            label.setVisible(bool(line))

    def open_credits(self):
        """Data credits: read on a worker (JMdict's date, README's names), then the card."""
        if self.card is not None:
            return
        self._press("data_credits", "open", read_credits, then=self._credits_read)

    def _credits_read(self, answer):
        if self.card is not None:
            return
        text, missing, licence = answer
        if missing:
            text = f"{text}\n\n{S.CREDITS_README_ALSO.format(names=', '.join(missing))}\n{S.README_POINTER}"
        self.card = CreditsCard(self.page.window(), text, licence, on_close=self._credits_closed)
        self.card.open()

    def _credits_closed(self):
        self.card = None

    # --- Kyou-SH2: *Tidy now* — Connect's count read now, then Tidy past the cap (`tidy.act`: Anki's write lock, on
    # a worker); its Undo is in Needs you
    def tidy_now(self):
        from app.cli.contract import CliError
        from app.connect import tidy
        settings, language = dict(self._settings() or {}), self.page.language

        def tidy_it():
            try:
                return tidy.act(settings, language)
            except CliError as e:
                return {"cards": 0, "why": e.message}

        def done(got):
            got = got or {}
            n = int(got.get("cards") or 0)
            if n:
                self.say(S.TIDY_DONE_ONE if n == 1 else S.TIDY_DONE.format(n=n), "connect_tidy")
            elif got.get("why"):
                self.say(S.TIDY_CANT.format(why=got["why"]), "connect_tidy")
            else:
                self.say(S.TIDY_NONE.format(why=got.get("say") or tidy.NOTHING), "connect_tidy")
            self._read_tidies()                     # a new tidy: *Put back…* lists it
        return self._press("connect_tidy", "tidy", tidy_it, then=done,
                           failed=lambda info: done({"why": str(info[1] if len(info) > 1 else info)}))

    # --- REMAKE (3.0.19; PROVISIONAL words): *Make my new cards again…* — the count on a worker (`tidy.act_remake_plan`:
    # Anki synced, read under its write lock, nothing deleted), then the sheet (REMAKE-KEEP, 3.0.22: a table of what
    # goes and what stays, `remake_sheet`; *from before* and *flagged and asked for* off, No by default), then the yes
    # on a worker (`tidy.act_remake`, the two ticks as given); its copy goes back through *Put back…*
    def remake_count(self):
        from app.cli.contract import CliError
        from app.connect import tidy
        settings, language = dict(self._settings() or {}), self.page.language

        def count():
            try:
                return tidy.act_remake_plan(settings, language)
            except CliError as e:
                return {"why": e.message}
        return self._press("connect_remake", "remake", count, then=lambda got: self._remake_ask(language, got),
                           failed=lambda info: self._remake_said({"why": str(info[1] if len(info) > 1 else info)}))

    def _remake_ask(self, language, got):
        got = got or {}
        if language != self.page.language:
            return None
        if "made" not in got:
            return self._remake_said(got)
        from app.qt import remake_sheet
        if not remake_sheet.any_go(got):
            return self._remake_said({"say": _nothing_new()})
        from app.connect.settings_values import cap_of
        # the pace: the learner's own cap for this language, read as its control shows it (`get()` is frozen: a
        # per-language cap is a mapping, never a dict)
        cap = cap_of(catalog.plain((self._settings() or {}).get("connect_backlog_cap", 300)), language)
        pace = S.REMAKE_PACE.format(cap=cap) if cap else S.REMAKE_PACE_ALL
        sheet = []                                # this card's own table and ticks (the title is the sheet's)
        self.remake_card = confirm.ask(
            self.page, "", "\n\n".join([pace, S.REMAKE_SYNC, S.REMAKE_EDITS]), S.REMAKE_YES,
            S.REMAKE_YES_TIP.format(cap=cap) if cap else S.REMAKE_YES_TIP_ALL, default_no=True, danger=True,
            build=lambda card: sheet.append(remake_sheet.RemakeSheet(card, got)),
            on_answer=lambda yes: yes and self.remake_go(language, sheet[0].before, sheet[0].wide))
        self.remake_table = sheet[0]
        return self.remake_card

    def remake_go(self, language, before=False, wide=False):
        """The sheet's yes for the language it counted (never the one shown now, if the learner switched), its two
        ticks as they were at the yes."""
        from app.cli.contract import CliError
        from app.connect import tidy
        settings = dict(self._settings() or {})

        def go():
            try:
                return tidy.act_remake(settings, language, before=before, wide=wide)
            except CliError as e:
                return {"cards": 0, "why": e.message}

        def done(got):
            self._remake_said(got)
            self._read_tidies()                     # a new tidy: *Put back…* lists it
        return self._press("connect_remake", "remake", go, then=done,
                           failed=lambda info: done({"why": str(info[1] if len(info) > 1 else info)}))

    def _remake_said(self, got):
        got = got or {}
        n = int(got.get("cards") or 0)
        if n:
            line = (S.REMAKE_DONE_LATER.format(n=n) if got.get("pending")
                    else S.REMAKE_DONE.format(n=n, q=int(got.get("queued") or 0)))
            if got.get("studied"):
                line += S.REMAKE_STUDIED.format(words="、".join(got["studied"]))
        elif got.get("why"):
            line = S.REMAKE_CANT.format(why=got["why"])
        else:
            line = S.REMAKE_NONE.format(why=got.get("say") or _nothing_new())
        self.say(line, "connect_remake")
        return None

    # --- Kyou-SH3 part 2: *Put back…* — the last 10 tidies (`tidy.past`), each with the Undo *Needs you* gives the
    # newest (`tidy.act_undo`: its rules hold for every one); one already put back, or whose copy is gone, is shown so
    # and can't be pressed; the press reads the list again on a worker, then the menu opens
    # --- AUDIO-FILL (3.0.21; PROVISIONAL words): *Card sound*'s *Add sound* — real sound on every card that can get it
    # now (`card_sound.press`, on a worker: the AI voice's cards stay Connect's quiet-PC pass), a toast with its Undo,
    # the count read again after; *Remove all AI audio…* — the count first (`card_sound.press_remove`), then the sheet
    # (No by default), the removal on a worker, a toast with its Undo (`press_undo`: the same run record)
    def _read_sound(self):
        if "count" not in self.parts.get("card_sound_add", {}):
            return                                        # (its row not built yet: read when it is)
        language = self.page.language
        asked = self._sound_asked = getattr(self, "_sound_asked", 0) + 1    # the latest read wins: two reads on the
        self._run(read_sound, language, self._settings(),                 # pool may land in either order
                  then=lambda got, lang=language: asked == self._sound_asked and self._sound(lang, got))

    def _sound(self, language, got):
        from PyQt6 import sip
        count = self.parts.get("card_sound_add", {}).get("count")
        if count is None or sip.isdeleted(count) or language != self.page.language:
            return False
        line = sound_count_line(got)
        count.setToolTip(sound_count_tip(got))
        if count.text() != line or count.isVisible() != bool(line):
            with self.page._keeping(self.page._last):
                count.setText(line)
                count.setVisible(bool(line))
        return True

    def _toast(self, got, language, row_id, back=None):
        """A press's answer: the window's toast with its Undo (`needs.sound_added`; `back` its Undo's words), or its
        words alone."""
        from app.connect import card_sound
        from app.qt import needs
        if self.shell is None or not hasattr(self.shell, "toasts"):
            return self.say(sound_words(got), row_id)
        needs.sound_added(self.shell, got, lambda text: self.say(text, row_id), card_sound.press_undo, language,
                          self._settings, failed=lambda info: self.say(S.SOUND_CANT.format(why=info[1]), row_id),
                          back=back)
        return None

    def add_sound(self):
        language = self.page.language
        settings = dict(self._settings() or {})

        def go():
            from app.connect import card_sound
            return card_sound.press(language, settings)

        def done(got):
            self._toast(got or {}, language, "card_sound_add")
            self._read_sound()
        return self._press("card_sound_add", "add", go, then=done,
                           failed=lambda info: self.say(S.SOUND_CANT.format(why=info[1]), "card_sound_add"))

    def remove_ai_count(self):
        language = self.page.language
        settings = dict(self._settings() or {})

        def count():
            from app.connect import card_sound
            return card_sound.press_remove(language, settings)
        return self._press("card_sound_remove_ai", "remove", count, then=lambda got: self._remove_ask(language, got),
                           failed=lambda info: self.say(S.SOUND_CANT.format(why=info[1]), "card_sound_remove_ai"))

    def _remove_ask(self, language, got):
        got = got or {}
        if language != self.page.language:
            return None
        if not got.get("ok"):
            self.say(S.SOUND_CANT.format(why=got.get("say") or strings.NEEDS_SOUND_NONE), "card_sound_remove_ai")
            return None
        n = int(got.get("cards") or 0)
        if not n:
            self.say(S.SOUND_REMOVE_NONE, "card_sound_remove_ai")
            return None
        body = S.SOUND_REMOVE_BODY
        if got.get("voice"):
            body = f"{body}\n\n{S.SOUND_REMOVE_VOICE_ON}"
        self.remove_card = confirm.ask(
            self.page, S.SOUND_REMOVE_ASK_ONE if n == 1 else S.SOUND_REMOVE_ASK.format(n=n), body, S.SOUND_REMOVE_YES,
            S.SOUND_REMOVE_YES_TIP, default_no=True, danger=True,
            on_answer=lambda yes: yes and self.remove_ai_go(language))
        return self.remove_card

    def remove_ai_go(self, language):
        """The sheet's yes for the language it counted (never the one shown now, if the learner switched)."""
        settings = dict(self._settings() or {})

        def go():
            from app.connect import card_sound
            return card_sound.press_remove(language, settings, confirm=True)

        def done(got):
            got = got or {}
            n = int(got.get("removed") or 0)
            if got.get("ok") and n:
                line = S.SOUND_REMOVED_ONE if n == 1 else S.SOUND_REMOVED.format(n=n)
            elif got.get("say"):
                line = S.SOUND_CANT.format(why=got["say"])
            else:
                line = S.SOUND_REMOVE_NONE
            self._toast({"id": got.get("id"), "ok": False, "say": line}, language, "card_sound_remove_ai",
                        back=(S.SOUND_BACK, S.SOUND_BACK_KEPT))
            self._read_sound()
        return self._press("card_sound_remove_ai", "remove", go, then=done,
                           failed=lambda info: self.say(S.SOUND_CANT.format(why=info[1]), "card_sound_remove_ai"))

    def _read_tidies(self):
        if "back" not in self.parts.get("connect_tidy", {}):
            return                                        # (its row not built yet: read when it is)
        language = self.page.language
        self._run(read_tidies, language, then=lambda rows, lang=language: self._tidies(lang, rows))

    def _tidies(self, language, rows):
        back = self.parts.get("connect_tidy", {}).get("back")
        if back is None or language != self.page.language:
            return False
        if rows is None:                                  # couldn't be read just now: on, its press reads again
            back.setEnabled(True)
            back.setToolTip(S.TIDY_PUT_BACK_TIP)
            return True
        self.past_tidies = list(rows)
        back.setEnabled(bool(self.past_tidies))
        back.setToolTip(S.TIDY_PUT_BACK_TIP if self.past_tidies else S.TIDY_PUT_BACK_NONE)
        return True

    def put_back(self):
        language = self.page.language
        return self._press("connect_tidy", "back", read_tidies, language, key=PUT_BACK_KEY,
                           then=lambda rows, lang=language: self._offer_tidies(lang, rows))

    def _offer_tidies(self, language, rows):
        from PyQt6.QtGui import QAction
        from PyQt6.QtWidgets import QMenu
        from app.connect import tidy
        if not self._tidies(language, rows):
            return None
        if rows is None:
            self.say(S.TIDY_PUT_BACK_UNREAD, "connect_tidy")
            return None
        if not self.past_tidies:
            self.say(S.TIDY_PUT_BACK_NONE, "connect_tidy")
            return None
        back = self.parts["connect_tidy"]["back"]
        menu = QMenu(back)
        menu.setObjectName("rowmenu")
        menu.setToolTipsVisible(True)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        tips = {tidy.CAN: S.TIDY_PAST_TIP, tidy.PUT_BACK: S.TIDY_PAST_BACK_TIP, tidy.GONE: S.TIDY_PAST_GONE_TIP}
        for past in self.past_tidies:
            act = QAction(tidy_line(past), menu)
            act.setToolTip(tips.get(past["can"], S.TIDY_PAST_TIP))
            act.setEnabled(past["can"] == tidy.CAN)        # a tidy goes back once; one with no copy can't
            act.triggered.connect(lambda _c=False, tidy_id=past["id"]: self.put_back_tidy(tidy_id))
            menu.addAction(act)
        self.parts["connect_tidy"]["menu"] = menu
        menu.popup(back.mapToGlobal(QPoint(0, back.height())))
        return menu

    def put_back_tidy(self, tidy_id):
        from app.cli.contract import CliError
        from app.connect import tidy
        settings, language = dict(self._settings() or {}), self.page.language

        def undo_it():
            try:
                return tidy.act_undo(settings, language, tidy_id)
            except CliError as e:
                return {"why": e.message}

        def done(got):
            from app.qt import needs
            self.say(needs.tidy_back_said(got), "connect_tidy")
            self._read_tidies()
            page = getattr(self.shell, "needs_you", None)          # its *Needs you* card, if it still shows: updated
            if page is not None and hasattr(page, "refresh"):
                page.refresh()
        return self._press("connect_tidy", "back", undo_it, then=done, key=PUT_BACK_KEY,
                           failed=lambda info: done({"why": str(info[1] if len(info) > 1 else info)}))

    # --- W3.2 L3: *Remove downloaded covers* — the shell's fetcher (Q7's `remove_downloaded`: the writer's
    # `forget_covers`, on a worker); the user's covers and the art beside the files stay
    def remove_covers(self):
        make = getattr(self.shell, "cover_fetcher", None)
        fetcher = make() if make is not None else None
        if fetcher is None:
            self.say(strings.COVERS_REMOVE_NONE, "remove_downloaded_covers")
            return None

        def done(number):
            from app.qt import covers as qcovers
            if number is None:
                self.say(strings.COVER_CANT, "remove_downloaded_covers")
                return
            qcovers.ask_again()
            self.say(strings.COVERS_REMOVED, "remove_downloaded_covers")
        return self._press("remove_downloaded_covers", "remove", fetcher.remove_downloaded, then=done,
                           failed=lambda _info: done(None))
    # --- end W3.2 L3

    def remove_line_sounds(self):
        """*What's taking space?*, the YouTube lines' sound: every kept one gone, on a worker (LINE-SOUND)."""
        from app import line_sounds
        return self._press("youtube_line_sound", "remove", line_sounds.remove_all, key="line_sounds:remove",
                           then=lambda gone: self.say(strings.SOUNDS_LEFT if gone[1] else strings.SOUNDS_REMOVED,
                                                      "youtube_line_sound"),
                           failed=lambda _info: self.say(strings.SOUNDS_LEFT, "youtube_line_sound"))

    # --- Export ---------------------------------------------------------------------------------------------------- #
    def export(self, row_id):
        """An Export row's click: what its export needs asked for in turn, then the export on a worker."""
        if self._exporting is not None:
            self.say(S.EXPORT_BUSY, row_id)
            return
        self._exporting = row_id
        self._press(row_id, "export", ready_to_export, EXPORTS[row_id],
                    then=lambda not_ready: self._export_ready(row_id, not_ready),
                    failed=lambda info: self._exported(row_id, None, info))

    def _export_ready(self, row_id, not_ready):
        from app import exports
        if not_ready is not None:
            self.say(flat(not_ready.message), row_id)
            self._grey(None)
            return
        needs = exports.NEEDS[EXPORTS[row_id]]
        if "format" in needs:
            self.pop = FormatPop(self.page.window(), self.parts[row_id]["export"], self._format,
                                 on_pick=lambda fmt: self._export_to(row_id, fmt), on_close=self._export_dropped)
            self.pop.open()
        elif "confirm" in needs:
            confirm.ask(self.page, exports.SENTENCE_WARNING_TITLE, exports.SENTENCE_WARNING, exports.SENTENCE_CONFIRM,
                        S.EXPORT_CONFIRM_TIP, default_no=True,
                        on_answer=lambda yes: self._export_to(row_id, "anki") if yes else self._grey(None))
        else:
            self._export_to(row_id, None)

    def _export_dropped(self):
        self.pop = None
        self._grey(None)

    def _export_to(self, row_id, fmt):
        """The destination asked (2.4's Save-as: its name, title and file type), then the export on a worker."""
        from app import exports
        self.pop = None
        export = EXPORTS[row_id]
        if fmt != "anki":
            self._format = fmt
        ext, types, name, title = exports.save_as(fmt or "txt", exports.INITIAL_NAMES[export])
        path, _filter = QFileDialog.getSaveFileName(self.page, title, name,
                                                    ";;".join(f"{label} ({pattern})" for label, pattern in types))
        if not path:
            self._grey(None)
            return
        if not path.lower().endswith(ext):
            path += ext
        self._press(row_id, "export", run_export, export, self.page.language, fmt, os.path.normpath(path),
                    self.services, busy=S.EXPORT_RUNNING.format(name=catalog.ROW[row_id].label),
                    then=lambda outcome: self._exported(row_id, outcome),
                    failed=lambda info: self._exported(row_id, None, info))

    def _exported(self, row_id, outcome, info=None):
        from app import exports
        if outcome is None:
            outcome = exports.Outcome("failed", None, 0, exports.FAILED.format(error=info[0] if info else ""))
        if outcome.message:
            self.say(flat(outcome.message), row_id)
        self._grey(None)

    def _grey(self, row_id):
        """`row_id`'s export under way (one at a time: another row's Export says so); None: none. Round 8 row 45: never
        greyed — the pressed row's arc turns while its readiness is read and while it writes (`_press`)."""
        self._exporting = row_id
