"""The Anki window in Qt (W3.4 row 3; `app/qt/anki_window.py`, its rules in `app/anki_window.py`): the port of the Tk
`AnkiSyncGui`, every control of its inventory (§1) and both confirmations (§2), its data-safety contract (§4) and the
fixes of its latent defects (§9).

What a wrong answer would cost: known words appended twice at once (the window's sync beside the automatic one), read
by merely opening the window (S16), or read while an update waits; a Replace that writes numbers the user never saw,
or that a stray Esc / Enter confirms; the words dismissed in Migaku dropped with no backup holding them; a Restore that
puts back something else than it says; a window still writing the old language's file after a switch, or a job's
result lost when the window switched or closed; a dead or untipped control.

Anki is the suite's fake collection behind a patched `urllib.request.urlopen` (loopback-only; never live Anki); real
Japanese and Chinese words from `tests/Test Resources/`; a temp `SURASURA_TEST_ROOT`, offscreen.
"""
import json
import os
import threading

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app import anki_sync, settings_manager
from app.path_utils import get_user_files_path
from app.qt import anki_window as QAW
from app.qt import confirm, shell, strings, windows
from tests.qt.conftest import wait_until
from tests.qt.test_wiring import problems
from tests.test_anki_window import FakeAnki

WORDS = ["冒険", "準備", "危険", "価値", "冒険家", "有名", "素晴らしい", "求める"]


@pytest.fixture
def main(qapp, ja_resources_dir):
    with open(os.path.join(ja_resources_dir, "context_test.txt"), encoding="utf-8") as f:
        text = f.read()
    assert all(w[:2] in text for w in WORDS), "real words from the shared Japanese resources"
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.show()
    yield win
    win.close()
    services.shutdown(0.5)
    # Every settings write lands while the test root is still set: a writer finishing after the test would take the
    # settings lock in the REAL local data folder (it made %LOCALAPPDATA%\Houseki\Surasura\<key> once).
    assert services.settings.flush(10)


@pytest.fixture
def anki(monkeypatch):
    fake = FakeAnki([{"word": w, "deck": "TheBank"} for w in WORDS[:3]], decks=["Grammar"])
    monkeypatch.setattr("urllib.request.urlopen", fake)
    return fake


def _doors(monkeypatch, *doors):
    """Stand-in openers, each in place of the real one of its name (row 2's `apkg_known` is real on this line)."""
    names = {d.name for d in doors}
    monkeypatch.setattr(windows, "OPENERS", [o for o in windows.OPENERS if o.name not in names] + list(doors))


def _choose(main, language="ja", decks=("TheBank",), **extra):
    """Choices already saved (a returning user), written before the window opens."""
    changes = {"anki_sync_decks": {language: list(decks)}}
    changes.update(extra)
    main.services.settings.set(changes, now=True)


def _open(main, connect=True):
    w = windows.show(main, QAW.NAME, QAW.AnkiWindow)
    if connect:
        w.refresh_connection()
        assert wait_until(lambda: not w._probing)
    assert wait_until(lambda: w._known is not None)
    return w


def _idle(main, w):
    assert wait_until(lambda: not w.busy() and not main.services.registry.live("anki-sync"), 10)
    QApplication.processEvents()


def _file(language="ja"):
    return os.path.join(get_user_files_path(language), "KnownWord.json")


def _bytes(path):
    with open(path, "rb") as f:
        return f.read()


def _words(language="ja"):
    with open(_file(language), encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else data["words"]


def _trash(language="ja"):
    folder = os.path.join(get_user_files_path(language), ".trash")
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def _migaku(ja_resources_dir):
    """A slice of the Migaku-shaped export: KNOWN, LEARNING, UNKNOWN and IGNORED entries."""
    with open(os.path.join(ja_resources_dir, "KnownWord.json"), encoding="utf-8") as f:
        data = json.load(f)
    picked = [w for w in data["words"] if w["knownStatus"] == "KNOWN"][:20]
    for status in ("LEARNING", "UNKNOWN", "IGNORED"):
        picked += [w for w in data["words"] if w["knownStatus"] == status][:3]
    data["words"] = picked
    os.makedirs(os.path.dirname(_file()), exist_ok=True)
    with open(_file(), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return data


def _saved(main):
    assert main.services.settings.flush(5)
    return settings_manager.load_settings()


def _say_no_with(key):
    QTest.keyClick(QApplication.focusWidget(), key)
    QApplication.processEvents()


class _Gate:
    """Holds `anki_sync.sync` mid-way, as a slow Anki would. The real sync runs only once the test opened the gate: a
    test that fails first leaves a thread that raises when its test ended (`close`), never one that later syncs with the
    real `urlopen` outside the test root (AD3-4)."""
    made = []

    def __init__(self, monkeypatch):
        self.event, self.modes, self.ended, self.inside = threading.Event(), [], False, []
        real = anki_sync.sync

        def held(*args, **kw):
            self.modes.append("full" if kw.get("full") else "delta")
            self.inside.append(1)
            try:
                if not self.event.wait(10) or self.ended:
                    raise RuntimeError("the gate was never opened by its test")
                return real(*args, **kw)
            finally:
                self.inside.pop()
        monkeypatch.setattr(anki_sync, "sync", held)
        _Gate.made.append(self)

    def close(self):
        """The test ended: a held sync gives up, and is waited for (it never outlives its test)."""
        self.ended = True
        self.event.set()
        assert wait_until(lambda: not self.inside, 10), "a held sync outlived its test"


@pytest.fixture(autouse=True)
def _no_anki_seen(monkeypatch):
    # UXC 4: the window's look asks whether an Anki runs when nothing answers — this PC's own Anki never steers a test
    from app import ankiconnect_addon
    monkeypatch.setattr(ankiconnect_addon, "running", lambda: False)


@pytest.fixture(autouse=True)
def _gates_closed(monkeypatch):
    # Asks for monkeypatch first, so the fakes are undone only after every gate of the test was closed (after `main`).
    yield
    while _Gate.made:
        _Gate.made.pop().close()


# --- every control, wired (inv §1) ------------------------------------------------------------------------------ #
def test_every_control_is_wired_tipped_and_named_with_both_doors(main, anki, monkeypatch):
    opened = []
    doors = [windows.Opener("backfill", "Backfill", "x", windows.always, lambda s: opened.append("backfill")),
             windows.Opener("apkg_known", "Import .apkg", "x", windows.always, lambda s: opened.append("apkg"))]
    _doors(monkeypatch, *doors)
    _choose(main)
    w = _open(main)
    assert w.windowTitle() == "Anki known words — Surasura"
    assert not w.btn_backfill.isHidden() and not w.btn_apkg.isHidden()
    assert w.deck_list.count() == 1
    found, walked = problems(w)
    assert found == [] and walked >= 9      # ⟳, Backfill, ✕, .apkg, Restore, Replace, Sync, three switches


def test_the_recheck_is_the_same_glyph_button_as_needs_yous(main, anki):
    # the lead (12-09): one rule for ⟳ — the Anki window's re-check is the glyph *Needs you*'s Check again reuses,
    # and it fell back to the same small, low symbol font; drawn by the same helper, one height on its middle
    from app import theme
    from app.qt import style
    _choose(main)
    w = _open(main)
    b = w.btn_recheck
    assert isinstance(b, style.GlyphButton) and b.text() == strings.ANKI_RECHECK
    assert b.accessibleName() == strings.ANKI_RECHECK_NAME and b.toolTip() == strings.ANKI_RECHECK_TIP
    ink = b.ink().boundingRect()
    assert ink.height() == pytest.approx(theme.size("icon-glyph", style.current()[1]), abs=0.01)
    assert (ink.center().x(), ink.center().y()) == pytest.approx((b.width() / 2, b.height() / 2), abs=0.01)
    assert not any(isinstance(x, style.GlyphButton) for x in (w.btn_sync, w.btn_replace, w.btn_backfill))


def test_the_anki_door_is_on_the_settings_tab_and_opens_one_window(main):
    op = next(o for o in windows.OPENERS if o.name == "anki")
    row = windows.launchers(main, main.page_widgets["settings"])      # the Settings tab's doors, as the shell will build them
    assert not row.buttons["anki"].isHidden()
    a = windows.launch(main, op)
    b = windows.launch(main, op)
    assert a is b and isinstance(a, QAW.AnkiWindow)


def test_not_connected_says_so_plainly_and_only_the_recheck_works(main, monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", FakeAnki(offline=True))
    _choose(main)
    w = _open(main)
    assert w.state.text() == strings.ANKI_STATE_CLOSED and w.status.text() == strings.ANKI_CLOSED_LINE
    assert w.btn_recheck.isEnabled()
    assert not any(b.isEnabled() for b in (w.btn_sync, w.btn_replace, w.add_box, w.box_field1, w.box_field2))


def test_a_permission_prompt_is_shown_as_anki_wrote_it(main, monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", FakeAnki(permission="denied"))
    w = _open(main)
    assert "permission" in w.status.text() and w.state.text() == strings.ANKI_STATE_CLOSED


def test_connected_it_shows_the_studied_counts_the_fields_and_the_known_total(main, anki, ja_resources_dir):
    _migaku(ja_resources_dir)
    _choose(main)
    w = _open(main)
    assert w.state.text() == strings.ANKI_STATE_CONNECTED and "AnkiConnect 6" in w.state.toolTip()
    row = w.deck_list.itemWidget(w.deck_list.item(0))
    assert strings.ANKI_STUDIED.format(n=3) in [lab.text() for lab in row.findChildren(type(w.total))]
    assert w.resolved.text() == "Lapis → Expression" and w.skipped.isHidden()
    assert w.total.text() == f"{anki_sync.count_known('ja'):,}"
    assert [w.add_box.itemText(i) for i in range(w.add_box.count())] == ["Grammar"]


def test_a_deck_removed_while_anki_is_checked_never_leaves_the_check_again_off(main, anki, monkeypatch):
    """A scope read asked during the probe makes the probe's answer stale; the window must still know the probe ended
    (else ⟳ stays off for good)."""
    from app import anki_window as AW
    _choose(main, decks=("TheBank", "Grammar"))
    w = _open(main)
    gate, real = threading.Event(), AW.read_probe
    monkeypatch.setattr(AW, "read_probe", lambda *a: (gate.wait(10), real(*a))[1])
    w.refresh_connection()
    assert not w.btn_recheck.isEnabled()
    w.remove_deck("Grammar")
    gate.set()
    assert wait_until(lambda: w.btn_recheck.isEnabled())
    assert w.decks == ["TheBank"]
    assert w.state.text() == strings.ANKI_STATE_CONNECTED, "never left saying checking…"


def test_a_named_field_that_a_note_type_lacks_is_named_as_skipped(main, anki):
    anki.add(WORDS[4], deck="TheBank", model="Migaku Japanese", fields=[("Target Word", WORDS[4])])
    _choose(main, **{"anki_sync_fields": {"ja": ["Expression"]}})
    w = _open(main)
    assert w.resolved.text() == "Lapis → Expression"
    assert w.skipped.text() == strings.ANKI_SKIPPED.format(model="Migaku Japanese") and not w.skipped.isHidden()
    assert w.box_field2.isEnabled(), "Also read waits for a named word field: here there is one"


def test_a_word_field_holding_sentences_is_said_under_the_fields(main, anki):
    """Sonic's alpha 9 try (Word field = Sentence): one plain line under the fields says every word in it counts as
    known and names the field for the card's own word; choosing Expression takes it away once Anki is read again."""
    _choose(main, **{"anki_sync_fields": {"ja": ["Sentence"]}})
    w = _open(main)
    assert not w.sentences.isHidden() and w.sentences.text() == strings.ANKI_SENTENCES.format(field="Expression")
    w.box_field1.activated.emit(w.box_field1.findData("Expression"))
    assert w.sentences.isHidden(), "cleared at once for the field chosen now"
    assert wait_until(lambda: w._scope_press is None)
    assert w.sentences.isHidden() and w.resolved.text() == "Lapis → Expression"


def test_the_sentences_line_goes_with_the_language_it_was_read_for(main, anki):
    """The line names the Japanese decks' word field: the window switched to Chinese (Anki not read again yet) never
    keeps saying it (the adversary's finding 2)."""
    _choose(main, **{"anki_sync_fields": {"ja": ["Sentence"]}})
    w = _open(main)
    assert not w.sentences.isHidden()
    w._connected = False                                  # Anki closed meanwhile: nothing reads the new scope
    w.language_changed("zh")
    assert w.sentences.isHidden() and w._sentences == []


# --- nothing written by opening (S16, IK-13) ------------------------------------------------------------------- #
def test_the_first_open_pick_is_shown_and_saved_only_on_the_first_action(main, anki):
    w = _open(main)
    assert w.decks == ["TheBank"] and w.status.text() == strings.ANKI_PICKED
    assert (_saved(main).get("anki_sync_decks") or {}).get("ja") is None, "opening the window wrote nothing"
    w.btn_sync.click()
    _idle(main, w)
    assert _saved(main)["anki_sync_decks"]["ja"] == ["TheBank"]
    assert [x["dictForm"] for x in _words()] == WORDS[:3]


def test_adding_and_removing_a_deck_saves_this_languages_choice_alone(main, anki):
    _choose(main, **{"anki_sync_decks": {"ja": ["TheBank"], "zh": ["中文"]}})
    w = _open(main)
    w.add_box.activated.emit(0)                            # Grammar
    assert wait_until(lambda: w.decks == ["TheBank", "Grammar"])
    assert _saved(main)["anki_sync_decks"] == {"ja": ["TheBank", "Grammar"], "zh": ["中文"]}
    w.deck_list.setCurrentRow(0)
    QTest.keyClick(w.deck_list, Qt.Key.Key_Delete)
    assert w.decks == ["Grammar"]
    row = w.deck_list.itemWidget(w.deck_list.item(0))
    from PyQt6.QtWidgets import QToolButton
    row.findChild(QToolButton).click()
    assert w.decks == [] and not w.no_decks.isHidden() and not w.btn_sync.isEnabled()
    assert _saved(main)["anki_sync_decks"] == {"ja": [], "zh": ["中文"]}


def test_delete_held_on_a_deck_takes_that_deck_out_alone(main, anki):
    # why: Qt picks the row beside one taken out, so a held or doubled Delete emptied the list, each deck saved away
    _choose(main, **{"anki_sync_decks": {"ja": ["TheBank", "Grammar"], "zh": ["中文"]}})
    w = _open(main)
    w.deck_list.setCurrentRow(0)
    for _press in range(3):
        QTest.keyClick(w.deck_list, Qt.Key.Key_Delete)
    assert w.decks == ["Grammar"] and w.deck_list.currentItem() is None and not w.deck_list.selectedItems()
    assert _saved(main)["anki_sync_decks"] == {"ja": ["Grammar"], "zh": ["中文"]}


def test_a_deck_taken_out_here_is_the_settings_rows_pick_and_the_waiting_count_is_read_again(main, anki,
                                                                                             monkeypatch):
    # why: the window saves its decks as an `update=` alone, which its listeners heard with no key, so the Settings
    # *Decks* row kept the earlier pick (a parent deck there takes every subdeck in Anki's search) and nothing read
    # the backlog again: *260 waiting* stayed after the deck holding them was taken out (#SYQF6C)
    asked = []

    class Automation:                                  # the service's ask, recorded (its read: test_services_automation)
        def decks_changed(self):
            asked.append(list((main.services.settings.get().get("anki_sync_decks") or {}).get("ja") or []))
    main.services.automation = Automation()
    _choose(main, **{"anki_sync_decks": {"ja": ["TheBank", "Grammar"], "zh": ["中文"]}})
    page = main.mount_settings()
    assert wait_until(lambda: page.built, 20)
    view = page.rows["anki_decks"]
    assert wait_until(lambda: getattr(view, "decks", None) is not None and view.decks.text() == "TheBank · Grammar")
    w = _open(main)
    w.deck_list.setCurrentRow(1)
    QTest.keyClick(w.deck_list, Qt.Key.Key_Delete)
    assert w.decks == ["TheBank"]
    assert _saved(main)["anki_sync_decks"] == {"ja": ["TheBank"], "zh": ["中文"]}
    assert wait_until(lambda: view.decks.text() == "TheBank", 5), "the row shows the pick the window saved"
    assert wait_until(lambda: ["TheBank"] in asked, 5), "the backlog is read again for the decks now chosen"


# --- Sync now: append-only, one job (inv §4) --------------------------------------------------------------------- #
def test_sync_is_an_anki_sync_job_and_a_second_press_while_it_runs_starts_nothing(main, anki, monkeypatch,
                                                                                  ja_resources_dir):
    before = _migaku(ja_resources_dir)["words"]
    _choose(main)
    w = _open(main)
    gate = _Gate(monkeypatch)
    w.btn_sync.click()
    assert wait_until(lambda: gate.modes)
    assert w.busy() and w.status.text() == strings.ANKI_SYNCING
    assert not w.box_field1.isEnabled(), "the scope never changes under a job (inv defect 4)"
    w.on_sync()
    w.on_replace()                                         # the gates themselves, not only the buttons' state
    w.btn_sync.click()
    live = main.services.registry.live("anki-sync")
    assert len(live) == 1 and live[0].label == strings.ANKI_JOB_SYNC
    gate.event.set()
    _idle(main, w)
    assert gate.modes == ["delta"], "one sync, a plain click: only what is new (the engine reads all on a first sync)"
    words = _words()
    assert words[:len(before)] == before, "append-only: every entry kept, in its order"
    assert [x["dictForm"] for x in words[len(before):]] == WORDS[:3]
    assert w.status.text() == strings.ANKI_SYNCED.format(moved="+3 words", scanned=3)
    assert w.delta.text() == "+3" and w.total.text() == f"{anki_sync.count_known('ja'):,}"


def test_the_line_and_the_number_say_how_far_the_count_beside_them_moved(main, monkeypatch):
    # Why: "+35 words" beside a count that went up by 14: the card's sentence was counted as a word. Once the sentence's
    # own words are read, the count goes on up, and the line with it; a card put away says a fall, never nothing.
    from tests.test_known_count import _recount
    from tests.test_known_follow import FIELDS, MarkedCollection
    fake = type("MarkedAnki", (MarkedCollection, FakeAnki), {})()
    note = fake.card("友達", "私は昨日駅で友達に会いました。")
    monkeypatch.setattr("urllib.request.urlopen", fake)
    _choose(main, anki_sync_fields={"ja": FIELDS}, known_from_anki=[], known_from_anki_chosen=True)
    w = _open(main)
    w.btn_sync.click()
    _idle(main, w)
    assert (w.total.text(), w.delta.text()) == ("1", "+1")
    assert w.status.text() == strings.ANKI_SYNCED.format(moved="+1 word", scanned=1)
    _recount("ja", _file())
    w.refresh_known()                                        # as the indexer's end has it do (`_automation_state`)
    now = anki_sync.count_known("ja")
    assert now > 1 and wait_until(lambda: w.total.text() == f"{now:,}")
    assert w.status.text() == strings.ANKI_SYNCED.format(moved=f"+{now} words", scanned=1)

    fake.note(note)["suspended"] = True
    w.btn_sync.click()
    _idle(main, w)
    fell = now - anki_sync.count_known("ja")
    assert fell > 0 and w.delta.text() == f"−{fell}"
    assert strings.moved_words(-fell) in w.status.text()


@pytest.mark.parametrize("language, words", [("ja", WORDS), ("zh", ["电脑", "蛋糕", "手机"])])
def test_an_older_read_landing_last_never_takes_the_number_back(main, anki, monkeypatch, language, words):
    # Why: two reads of the known words at once (a sync's end, then the indexer's): the older one, held up, landed last,
    # and the window went on saying the count from before.
    def know(some):
        path = _file(language)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"words": [{"dictForm": x, "knownStatus": "KNOWN"} for x in some]}, f, ensure_ascii=False)
    main.services.settings.set({"target_language": language}, now=True)
    know(words[:1])
    w = _open(main, connect=False)
    assert wait_until(lambda: w.language == language and w.total.text() == "1")
    real, held, read, landed = QAW.AW.known_view, threading.Event(), [], []

    def known_view(asked):
        view = real(asked)
        read.append(view.total)
        if len(read) == 1:                                   # the older read: its answer held until the newer landed
            held.wait(10)
        return view
    monkeypatch.setattr(QAW.AW, "known_view", known_view)
    show = w._show_known
    monkeypatch.setattr(w, "_show_known", lambda known, *a: (landed.append(known.total), show(known, *a))[1])
    w.refresh_known()
    assert wait_until(lambda: read == [1])
    know(words)
    w.refresh_known()
    assert wait_until(lambda: w.total.text() == str(len(words)))
    held.set()
    assert wait_until(lambda: landed == [len(words), 1])
    assert w.total.text() == str(len(words))


def test_shift_click_re_reads_every_card(main, anki, monkeypatch):
    _choose(main)
    w = _open(main)
    w.btn_sync.click()
    _idle(main, w)
    gate = _Gate(monkeypatch)
    gate.event.set()
    QTest.mouseClick(w.btn_sync, Qt.MouseButton.LeftButton)
    _idle(main, w)
    QTest.mouseClick(w.btn_sync, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
    _idle(main, w)
    assert gate.modes == ["delta", "full"]
    assert "Shift-click" in w.btn_sync.toolTip()


def test_its_result_reaches_the_automation_service(main, anki):
    heard = []
    main.services.automation = type("A", (), {"anki_synced": lambda self, r, lang: heard.append((r.added, lang)),
                                              "decks_changed": lambda self: None})()   # (the decks saved below)
    _choose(main)
    w = _open(main)
    w.btn_sync.click()
    _idle(main, w)
    assert heard == [(3, "ja")]


def test_nothing_starts_while_an_update_holds_the_children(main, anki, monkeypatch):
    from app import updater
    _choose(main)
    w = _open(main)
    monkeypatch.setattr(updater, "children_held", lambda: True)
    for press in (w.btn_sync.click, w.btn_replace.click):
        press()
        assert w.status.text() == strings.ANKI_UPDATE_WAITS and not w.busy()
    assert main.services.registry.snapshot() == () and not os.path.exists(_file())


def test_the_automatic_syncs_result_reads_the_numbers_again(main, anki):
    _choose(main)
    w = _open(main)
    assert w.total.text() == "0"
    anki_sync.sync("ja", "http://127.0.0.1:8765", ["TheBank"], [])
    from app.services.automation import State
    main.bridge.automation_changed.emit(State("synced", "ja", 3, 3, None, None, 7))
    assert wait_until(lambda: w.total.text() == "3")


def test_a_sync_by_hand_reads_the_known_words_once(main, anki, monkeypatch):
    """AD-6 (S19, update only what changed): *Sync now* ends as the automatic sync does — the service publishes SYNCED
    for the window's language (`Automation.anki_synced`, on the job's thread, before the window hears its result) — and
    the window's own end reads the numbers. One read, not two: the SYNCED of the window's own ended job is left to its
    `_ended`. An automatic sync's SYNCED with no job of the window's still reads them (the test above)."""
    from app.services.automation import State
    _choose(main)
    w = _open(main)
    reads = []
    real = QAW.AW.known_view
    monkeypatch.setattr(QAW.AW, "known_view", lambda language: (reads.append(language), real(language))[1])
    seq = [100]

    class Service:                                     # publishes as `AutoSync.ended` does, from the job's thread
        def decks_changed(self):
            pass

        def anki_synced(self, result, language):
            seq[0] += 1
            main.bridge.automation_changed.emit(State("synced", language, result.added, result.added, None, None,
                                                      seq[0]))
    main.services.automation = Service()
    w.btn_sync.click()
    _idle(main, w)
    assert wait_until(lambda: w.total.text() == "3" and reads)
    for _ in range(20):
        QApplication.processEvents()
    assert seq[0] == 101 and reads == ["ja"]


# --- Replace: dry run → the numbers → backup → write (inv §2, §4; a clean slate) ---------------------------------- #
def test_replace_asks_with_the_true_numbers_and_esc_and_enter_are_no(main, anki, ja_resources_dir):
    _migaku(ja_resources_dir)
    before = _bytes(_file())
    _choose(main)
    w = _open(main)
    now = anki_sync.count_known("ja")
    for no in (Qt.Key.Key_Escape, Qt.Key.Key_Return):
        w.btn_replace.click()
        assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
        card = w.question
        assert card.title.text() == strings.ANKI_REPLACE_TITLE
        assert card.body.text() == "\n".join([strings.ANKI_REPLACE_HEAD.format(now=now, after=3),
                                              strings.ANKI_REPLACE_ANKI.format(n=3),
                                              strings.ANKI_REPLACE_IGNORED[0].format(n=3), strings.ANKI_REPLACE_TAIL])
        assert "Graduates" not in card.body.text(), "no Graduates' words to keep: no line saying 0 are (IK-44)"
        assert "KnownWord.<date>.json" in card.yes.toolTip(), "the backup's name pattern is in Replace's tooltip"
        assert "Finished" not in card.body.text() and "earlier imports will be removed" not in card.body.text()
        assert card.default is card.no and card.yes.text() == strings.ANKI_REPLACE_YES
        assert wait_until(lambda: QApplication.focusWidget() is card.no)
        _say_no_with(no)
        assert wait_until(lambda: not w.busy())
        w.question = None
    assert _bytes(_file()) == before and _trash() == []


def test_replace_after_yes_backs_up_first_drops_the_ignored_words_and_says_so(main, anki, ja_resources_dir):
    """A clean slate from Anki: the words dismissed in Migaku are gone from the list file (they come back on the
    list), the backup taken first holds them, and the result line says how many came back."""
    data = _migaku(ja_resources_dir)
    before = _bytes(_file())
    ignored = [x for x in data["words"] if x["knownStatus"] == "IGNORED"]
    _choose(main)
    w = _open(main)
    w.btn_replace.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    w.question.yes.click()
    _idle(main, w)
    assert [x["dictForm"] for x in _words() if x.get("source") == "AnkiConnect"] == WORDS[:3]
    assert len(ignored) == 3 and [x for x in _words() if x["knownStatus"] == "IGNORED"] == []
    assert len(_trash()) == 1 and _bytes(os.path.join(get_user_files_path("ja"), ".trash", _trash()[0])) == before
    assert w.status.text() == (strings.ANKI_REPLACED.format(total=3, anki=3)
                               + strings.ANKI_REPLACED_IGNORED[0].format(n=3))
    assert "3 words you ignored in Migaku are no longer ignored (the backup keeps them)" in w.status.text()   # IK-2
    assert "Graduates" not in w.status.text()
    assert wait_until(lambda: not w.btn_restore.isHidden()), "a backup to put back: Restore previous shows"


def test_replace_whose_numbers_changed_meanwhile_asks_again_and_writes_nothing_until_yes(main, anki,
                                                                                         ja_resources_dir):
    _migaku(ja_resources_dir)
    before = _bytes(_file())
    _choose(main)
    w = _open(main)
    w.btn_replace.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    first = w.question
    anki.add(WORDS[3], deck="TheBank")                     # studied in Anki while the question was open
    first.yes.click()
    assert wait_until(lambda: w.question is not first and w.question.isVisible(), 10)
    assert w.question.title.text() == strings.ANKI_REPLACE_AGAIN_TITLE
    assert "→ 4\n• 4 from Anki" in w.question.body.text()
    assert w.busy() and _bytes(_file()) == before and _trash() == []
    w.question.yes.click()
    _idle(main, w)
    assert [x["dictForm"] for x in _words() if x.get("source") == "AnkiConnect"] == WORDS[:4]


def test_replace_from_an_empty_anki_never_asks_and_never_writes(main, monkeypatch, ja_resources_dir):
    _migaku(ja_resources_dir)
    before = _bytes(_file())
    monkeypatch.setattr("urllib.request.urlopen", FakeAnki([{"word": WORDS[0], "deck": "TheBank", "new": True}]))
    _choose(main)
    w = _open(main)
    w.btn_replace.click()
    _idle(main, w)
    assert "no words" in w.status.text() and getattr(w, "question", None) is None
    assert _bytes(_file()) == before and _trash() == []


# --- Restore previous (inv §2; defect 7) ------------------------------------------------------------------------ #
def test_restore_names_what_it_puts_back_enter_is_no_and_yes_backs_up_first(main, anki, ja_resources_dir):
    _migaku(ja_resources_dir)
    original, original_known = _bytes(_file()), anki_sync.count_known("ja")
    _choose(main)
    w = _open(main)
    w.btn_replace.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    w.question.yes.click()
    _idle(main, w)
    replaced = _bytes(_file())
    point_name = anki_sync.load_state("ja")["last_backup"]
    assert wait_until(lambda: not w.btn_restore.isHidden())
    w.question = None
    w.btn_restore.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    card = w.question
    when = QAW.AW.backup_time(point_name).strftime(strings.ANKI_WHEN)
    assert card.title.text() == strings.ANKI_RESTORE_TITLE.format(when=when)
    assert card.body.text() == strings.ANKI_RESTORE_BODY.format(now=3, then=original_known)
    assert card.default is card.no
    assert wait_until(lambda: QApplication.focusWidget() is card.no)
    _say_no_with(Qt.Key.Key_Return)
    assert wait_until(lambda: not w.busy()) and _bytes(_file()) == replaced
    w.question = None
    w.btn_restore.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    w.question.yes.click()
    _idle(main, w)
    assert _bytes(_file()) == original
    assert len(_trash()) == 2, "the replaced list was backed up before the restore"
    assert w.status.text() == strings.ANKI_RESTORED.format(total=anki_sync.count_known("ja"))


def test_restore_puts_back_only_the_list_it_named_and_asks_again_when_that_changed(main, anki, ja_resources_dir):
    """A Replace made elsewhere (another program) while the Restore question is open changes what "previous" is: the
    yes restores nothing and the window asks again, naming the new one."""
    _migaku(ja_resources_dir)
    _choose(main)
    w = _open(main)
    w.btn_replace.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    w.question.yes.click()
    _idle(main, w)
    w.question = None
    w.btn_restore.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    first = w.question
    anki.add(WORDS[3], deck="TheBank")
    anki_sync.replace("ja", "http://127.0.0.1:8765", ["TheBank"], [])     # elsewhere, meanwhile
    meanwhile = _bytes(_file())
    first.yes.click()
    assert wait_until(lambda: w.question is not first and w.question.isVisible(), 10)
    assert w.status.text() == strings.ANKI_RESTORE_CHANGED and w.busy()
    assert _bytes(_file()) == meanwhile, "nothing restored on the stale yes"
    assert "→ 3" in w.question.body.text()                 # the newest previous list: Anki's three words
    w.question.yes.click()
    _idle(main, w)
    assert [x["dictForm"] for x in _words() if x.get("source") == "AnkiConnect"] == WORDS[:3]


# --- the language (🧭 IK-12; inv defect 3) ---------------------------------------------------------------------- #
def test_idle_it_follows_the_main_windows_language(main, anki):
    _choose(main, **{"anki_sync_decks": {"ja": ["TheBank"], "zh": ["中文"]}})
    w = _open(main)
    main.services.settings.set({"target_language": "zh"})
    assert wait_until(lambda: w.language == "zh" and w.decks == ["中文"])
    assert wait_until(lambda: not w._probing)
    assert w.heading.toolTip().startswith("Sync adds the words from Chinese cards")


def test_a_switch_during_a_sync_waits_for_it_its_result_goes_to_the_bar_and_only_its_language_is_written(
        main, anki, monkeypatch):
    _choose(main, **{"anki_sync_decks": {"ja": ["TheBank"], "zh": ["中文"]}})
    w = _open(main)
    gate = _Gate(monkeypatch)
    w.btn_sync.click()
    assert wait_until(lambda: gate.modes)
    main.services.settings.set({"target_language": "zh"})
    assert main.services.settings.flush(5)
    QTest.qWait(100)        # a window, kept on purpose: the switch must not cut the sync's language
    assert w.language == "ja" and w.busy(), "never cut: still the language it writes for"
    gate.event.set()
    _idle(main, w)
    line = strings.ANKI_SYNCED.format(moved="+3 words", scanned=3)
    assert wait_until(lambda: w.language == "zh")
    assert main.bar_line.full() == line
    assert [x["dictForm"] for x in _words("ja")] == WORDS[:3] and not os.path.exists(_file("zh"))
    assert w.status.text() == "" and w.decks == ["中文"]


# --- the doors (inv §1 #4, #19; defect 8) ------------------------------------------------------------------------ #
def test_without_their_openers_the_doors_are_hidden(main, anki, monkeypatch):
    # row 5's `backfill` and row 2's `apkg_known` (IK-41) taken away: (whether a real door shows also hangs on its module)
    monkeypatch.setattr(windows, "OPENERS", [o for o in windows.OPENERS if o.name not in ("backfill", "apkg_known")])
    w = _open(main, connect=False)
    assert w.btn_backfill.isHidden() and w.btn_apkg.isHidden()


def test_the_apkg_door_never_closes_this_window_even_mid_job(main, anki, monkeypatch):
    opened = []
    _doors(monkeypatch,
           windows.Opener("apkg_known", "Import .apkg", "x", windows.always, lambda s: opened.append("apkg")),
           windows.Opener("backfill", "Backfill", "x", lambda s, lang: lang == "ja", lambda s: opened.append("bf")))
    _choose(main)
    w = _open(main)
    gate = _Gate(monkeypatch)
    w.btn_sync.click()
    assert wait_until(lambda: gate.modes)
    w.btn_apkg.click()
    w.btn_backfill.click()
    assert opened == ["apkg", "bf"] and w.isVisible() and windows.opened(main, QAW.NAME) is w
    gate.event.set()
    _idle(main, w)
    assert w.status.text() == strings.ANKI_SYNCED.format(moved="+3 words", scanned=3), "its result is still shown"


def test_the_switches_save_their_own_key_and_the_first_pick_with_them(main, anki):
    w = _open(main)
    assert w._unsaved_pick
    w.chk_auto.click()
    w.chk_generate.click()
    saved = _saved(main)
    assert saved["anki_sync_auto"] is True and saved["anki_auto_generate"] is True
    assert saved["anki_sync_decks"]["ja"] == ["TheBank"], "a first action saves the pick shown"


# --- the fix round (2026-10-14/15: IK-41…46, AD3-1…9) ------------------------------------------------------------ #
def test_a_gate_its_test_never_opened_gives_up_and_never_runs_the_real_sync(monkeypatch):
    """AD3-4: a held sync left by a failing test raises when its test ends; it never syncs later, unguarded."""
    ran = []
    monkeypatch.setattr(anki_sync, "sync", lambda *a, **k: ran.append(1))
    gate = _Gate(monkeypatch)
    _Gate.made.remove(gate)
    errors = []

    def call():
        try:
            anki_sync.sync("ja", "http://127.0.0.1:8765", ["TheBank"], [])
        except RuntimeError as e:
            errors.append(e)
    t = threading.Thread(target=call)
    t.start()
    assert wait_until(lambda: gate.modes)
    gate.close()
    t.join(5)
    assert not t.is_alive() and ran == [] and len(errors) == 1


def test_the_state_mark_takes_the_states_colour(main, anki, monkeypatch):
    """IK-42: the dot is teal / red in Tk; here the state's token (ok when connected, bad when not), by a property."""
    from PyQt6.QtGui import QPalette
    from app.qt import style
    _choose(main)
    w = _open(main)
    c = style.colours()

    def ink():
        return w.state.palette().color(QPalette.ColorRole.WindowText).name().lower()
    assert w.state.property("state") == "connected" and ink() == c["ok"].lower()
    monkeypatch.setattr("urllib.request.urlopen", FakeAnki(offline=True))
    w.refresh_connection()
    assert wait_until(lambda: not w._probing)
    assert w.state.property("state") == "closed" and ink() == c["bad"].lower()


def test_an_answer_that_changes_nothing_rebuilds_no_deck_row_no_field_box_and_no_offer(main, anki):
    """IK-43 (S19): the deck list, the add box and the field boxes are rebuilt only when what they show changed."""
    from PyQt6.QtWidgets import QLabel
    _choose(main, decks=("TheBank", "Grammar"))
    w = _open(main)
    before = (w.deck_paints, w.add_paints, w.field_paints)
    w.refresh_connection()
    assert wait_until(lambda: not w._probing)
    w._paint_controls()
    assert (w.deck_paints, w.add_paints, w.field_paints) == before, "the same answer: nothing rebuilt"
    anki.add(WORDS[3], deck="TheBank")                    # one more studied card: only the deck rows change
    w.refresh_connection()
    assert wait_until(lambda: not w._probing)
    assert w.deck_paints == before[0] + 1 and (w.add_paints, w.field_paints) == before[1:]
    assert strings.ANKI_STUDIED.format(n=4) in [lab.text() for lab in w.deck_list.findChildren(QLabel)]


def test_the_doors_are_asked_again_only_by_a_write_that_can_move_them_and_by_the_modules_look(main, anki,
                                                                                               monkeypatch):
    """IK-45: the base's door rule (IK-20) — asked on the language or a module's switch, and when the modules were
    looked for (Backfill's door names Junban); the window starts that look itself when no one has."""
    monkeypatch.setattr(windows, "_FOUND", {})
    monkeypatch.setattr(windows, "_LOOKING", set())
    monkeypatch.setattr(windows, "module_present", lambda name: name == "junban")    # the public repo has no modules/
    _doors(monkeypatch, windows.Opener("backfill", "Backfill", "x", lambda s, lang: s.get("enable_junban") is not False,
                                       lambda s: None, module="junban"))
    asked = []
    real = windows.available
    monkeypatch.setattr(windows, "available", lambda op, s, lang: (asked.append(op.name), real(op, s, lang))[1])
    w = _open(main, connect=False)
    assert wait_until(lambda: "junban" in windows._FOUND), "the window looked for the modules (on a worker)"
    assert wait_until(lambda: not w.btn_backfill.isHidden())
    asked.clear()
    main.services.settings.set({"anki_sync_auto": True})
    assert main.services.settings.flush(5)
    QTest.qWait(50)        # a window, kept on purpose: a write that moves no door asks none
    assert asked == [], "a write that moves no door asks none"
    main.services.settings.set({"enable_junban": False})
    assert main.services.settings.flush(5)
    assert wait_until(lambda: "backfill" in asked and w.btn_backfill.isHidden())


def test_replace_and_restore_writes_are_waited_for_at_quit_and_the_dry_run_and_sync_are_not(main, anki, monkeypatch,
                                                                                            ja_resources_dir):
    """AD3-1: Replace and Restore write two files (the list, then the state naming its backup): a quit waits for them;
    a sync or a dry run only appends or reads, and is never waited for."""
    _migaku(ja_resources_dir)
    _choose(main)
    w = _open(main)
    kinds = []
    real_submit = QAW.AW.submit

    def spy(registry, label, work, on_end, automation=None, language=None, on_quit="detach", **kw):
        job = real_submit(registry, label, work, on_end, automation, language, on_quit=on_quit, **kw)
        kinds.append((label, job.on_quit))
        return job
    monkeypatch.setattr(QAW.AW, "submit", spy)
    w.btn_sync.click()
    _idle(main, w)
    w.btn_replace.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    w.question.yes.click()
    _idle(main, w)
    w.question = None
    w.btn_restore.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    w.question.yes.click()
    _idle(main, w)
    assert kinds == [(strings.ANKI_JOB_SYNC, "detach"), (strings.ANKI_JOB_DRY, "detach"),
                     (strings.ANKI_JOB_REPLACE, "wait"), (strings.ANKI_JOB_RESTORE, "wait")]


def test_closed_after_yes_a_replace_whose_numbers_moved_says_so_in_the_bar(main, anki, monkeypatch, ja_resources_dir):
    """IK-46: the window can't ask again once closed: nothing was written, and the bar says so."""
    _migaku(ja_resources_dir)
    original = _bytes(_file())
    _choose(main)
    w = _open(main)
    w.btn_replace.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    held, real = threading.Event(), QAW.AW.run_replace
    monkeypatch.setattr(QAW.AW, "run_replace", lambda *a: (held.wait(10), real(*a))[1])
    w.question.yes.click()
    anki.add(WORDS[3], deck="TheBank")                    # Anki changes before the write reads it
    w.close()
    held.set()
    assert wait_until(lambda: main.bar_line.full() == strings.ANKI_REPLACE_MOVED_CLOSED, 10)
    assert wait_until(lambda: not main.services.registry.live("anki-sync"))
    assert _bytes(_file()) == original


def test_a_jobs_answer_after_the_window_closed_paints_nothing_and_each_relay_is_freed(main, anki, monkeypatch):
    """AD3-6: a dry run that ends after the window closed never builds its question; a job's relay goes with its job."""
    from app.qt import bridge
    _choose(main)
    w = _open(main)
    w.btn_sync.click()
    _idle(main, w)
    assert wait_until(lambda: not w.findChildren(bridge.Relay)), "the sync's relay was freed"
    held, real = threading.Event(), QAW.AW.run_dry
    monkeypatch.setattr(QAW.AW, "run_dry", lambda *a: (held.wait(10), real(*a))[1])
    asked = []
    monkeypatch.setattr(QAW.AnkiWindow, "_ask_replace", lambda self, *a, **k: asked.append(a))
    w.btn_replace.click()
    w.close()
    held.set()
    assert wait_until(lambda: not main.services.registry.live("anki-sync"))
    QTest.qWait(50)        # a window, kept on purpose: a closed window asks no replace question
    assert asked == []


def test_restore_saves_no_first_open_pick(main, anki, ja_resources_dir):
    """IK-46: Restore reads no deck: the first open's pick stays unsaved."""
    _migaku(ja_resources_dir)
    anki_sync.replace("ja", "http://127.0.0.1:8765", ["TheBank"], [])        # a previous list to put back
    w = _open(main)
    assert w._unsaved_pick
    w.btn_restore.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    w.question.no.click()
    assert wait_until(lambda: not w.busy())
    assert (_saved(main).get("anki_sync_decks") or {}).get("ja") is None and w._unsaved_pick


def test_picking_the_same_field_again_writes_nothing(main, anki, monkeypatch):
    """IK-46: a choice that changed nothing is no write (and no scope read)."""
    _choose(main, **{"anki_sync_fields": {"ja": ["Expression"]}})
    w = _open(main)
    writes = []
    real = main.services.settings.set
    monkeypatch.setattr(main.services.settings, "set", lambda *a, **k: (writes.append(a), real(*a, **k))[1])
    w.box_field1.activated.emit(w.box_field1.findData("Expression"))
    w.box_field2.activated.emit(0)                         # "—", as it was
    assert writes == []
    w.box_field1.activated.emit(0)                         # Auto: a change
    assert len(writes) == 1


def test_the_heading_tip_never_promises_that_nothing_is_removed_beside_replace(main):
    """AD3-11 / IK-46: Sync adds and never removes; Replace rebuilds (backed up first)."""
    w = _open(main, connect=False)
    tip = w.heading.toolTip()
    assert "Replace" in tip and "backed up" in tip


def test_a_scope_changed_while_the_first_probe_runs_is_the_scope_shown(main, anki, monkeypatch):
    """AD3-3: a deck changed while the opening probe runs: its answer, read for the old scope, is dropped and Anki read
    again for the new one."""
    _choose(main, decks=("TheBank", "Grammar"))
    w = _open(main, connect=False)
    gate, real, calls = threading.Event(), QAW.AW.read_probe, []
    monkeypatch.setattr(QAW.AW, "read_probe", lambda url, decks, sus, *more: (calls.append((list(decks), sus)),
                                                                              gate.wait(10), real(url, decks, sus,
                                                                                                  *more))[2])
    w.refresh_connection()
    assert wait_until(lambda: calls)
    w.remove_deck("Grammar")
    gate.set()
    assert wait_until(lambda: w._connected and not w._probing, 10)
    assert calls[-1] == (["TheBank"], w.suspended), "the answer shown was read for the new scope"
    assert set(w._counts) == {"TheBank"}


def test_the_two_switches_follow_a_write_made_elsewhere_and_write_nothing_back(main, anki, monkeypatch):
    """AD3-5: the Settings page (or anything) writes `anki_sync_auto` / `anki_auto_generate`: the window shows it."""
    w = _open(main, connect=False)
    assert not w.chk_auto.isChecked()
    writes = []
    real = main.services.settings.set
    main.services.settings.set({"anki_sync_auto": True, "anki_auto_generate": True})
    monkeypatch.setattr(main.services.settings, "set", lambda *a, **k: (writes.append(a), real(*a, **k))[1])
    assert wait_until(lambda: w.chk_auto.isChecked() and w.chk_generate.isChecked())
    assert writes == []


def test_the_apkg_link_opens_row_2s_deck_importer_and_this_window_stays(main, anki):
    """IK-41: the link is row 2's real opener (`apkg_known`), found by its name."""
    w = _open(main, connect=False)
    assert not w.btn_apkg.isHidden()
    w.btn_apkg.click()
    deck = windows.opened(main, "apkg_known")
    assert deck is not None and deck is not w and windows.opened(main, QAW.NAME) is w and w.isVisible()
    deck.close()


def test_replace_over_a_file_that_cannot_be_read_never_asks_and_says_why(main, anki, ja_resources_dir):
    """AD3-2: no false "0 known now" question; the reason in the status line, nothing written."""
    _migaku(ja_resources_dir)
    broken = _bytes(_file())[:200]
    with open(_file(), "wb") as f:
        f.write(broken)
    _choose(main)
    w = _open(main)
    w.btn_replace.click()
    _idle(main, w)
    assert getattr(w, "question", None) is None and w.status.text()
    assert _bytes(_file()) == broken and _trash() == []


def test_restore_asks_again_when_a_sync_changed_the_total_meanwhile(main, anki, ja_resources_dir):
    """AD3-8: the "now" total the user confirmed is checked too: a sync meanwhile restores nothing, asks again."""
    _migaku(ja_resources_dir)
    _choose(main)
    w = _open(main)
    w.btn_replace.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    w.question.yes.click()
    _idle(main, w)
    w.question = None
    w.btn_restore.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    first = w.question
    anki.add(WORDS[3], deck="TheBank")
    anki_sync.sync("ja", "http://127.0.0.1:8765", ["TheBank"], [])        # the automatic sync, meanwhile
    meanwhile = _bytes(_file())
    first.yes.click()
    assert wait_until(lambda: w.question is not first and w.question.isVisible(), 10)
    assert w.status.text() == strings.ANKI_RESTORE_CHANGED and _bytes(_file()) == meanwhile
    assert w.question.body.text().startswith("Known words: 4 →")
    w.question.no.click()
    assert wait_until(lambda: not w.busy())


def test_the_suspended_cards_counted_are_count_as_known_in_ankis_and_follow_its_pick(main, anki):
    """Kotoba-WS2: *Include suspended cards* folded into Settings' *Count as known in Anki* (its one home): the window
    has no switch of its own, its sync reads the studied suspended cards in the picked states (default Suspended +
    Marked; never red or green), and a pick made in Settings is the scope it reads next."""
    from app import anki_sync
    _choose(main)
    w = _open(main)
    assert not hasattr(w, "chk_suspended")
    assert w._snapshot()["suspended"] == anki_sync.counted_suspended(main.services.settings.get())
    assert "is:suspended" in w.suspended and "tag:marked" in w.suspended and "-flag:1" in w.suspended
    main.services.settings.set({"known_from_anki": ["suspended"], "known_from_anki_chosen": True})
    assert wait_until(lambda: "tag:marked" not in w.suspended)
    main.services.settings.set({"known_from_anki": []})
    assert wait_until(lambda: w.suspended is False), "nothing picked: no suspended card counts"


def test_automation_flipped_in_settings_moves_the_open_windows_suspended_scope(main, anki):
    """Kotoba-WS2F (the keeper's F2): with *Make cards for me* on, D29's *Automation* (`logic.automation`) decides
    whether Connect's signal reads the suspended cards or the window's sync counts them — an open window follows the
    flip, never syncing with the scope it opened with."""
    from app import anki_sync
    _choose(main, connect_enabled=True, **{"logic.automation": False})
    w = _open(main)
    assert w.suspended is not False and "is:suspended" in w.suspended       # Connect's signal off: the sync counts
    main.services.settings.set({"logic.automation": True})
    assert wait_until(lambda: w.suspended is False), "the signal reads them now: the sync counts none"
    assert w._snapshot()["suspended"] == anki_sync.counted_suspended(main.services.settings.get())
    main.services.settings.set({"logic.automation": False})              # and back: the sync counts them again
    assert wait_until(lambda: w.suspended is not False and "is:suspended" in w.suspended)
    assert w._unsaved_pick is False                                       # a returning learner's decks: nothing new


def test_a_settings_change_to_the_scope_never_saves_the_first_opens_deck_pick(main, anki):
    """Kotoba-WS2F (the keeper's F3, S16): a pick made in Settings re-reads the window's scope, but the decks the first
    open preselected stay unsaved until the learner acts in the window."""
    w = _open(main)
    assert w._unsaved_pick and w.decks == ["TheBank"]
    asked = w._probe_seq
    main.services.settings.set({"known_from_anki": ["suspended"], "known_from_anki_chosen": True})     # Settings' pick
    assert wait_until(lambda: w.suspended is not False and "tag:marked" not in w.suspended)
    assert wait_until(lambda: w._scope_asked > asked and w._scope_press is None), "Anki read for the new scope"
    assert (_saved(main).get("anki_sync_decks") or {}).get("ja") is None, "the window's pick was never the learner's"
    assert w._unsaved_pick
    w.btn_sync.click()                                    # the learner's first action here: now it is saved
    _idle(main, w)
    assert _saved(main)["anki_sync_decks"]["ja"] == ["TheBank"]


def test_while_its_job_waits_its_turn_the_line_says_so(main, anki):
    """IK-58: the window's job waits behind another known-words job (an import, the automatic sync): the line says
    what it waits for, then that it syncs once it runs."""
    _choose(main)
    w = _open(main)
    other = main.services.registry.submit("known-import", "Importing known words", lambda job: None)
    w.btn_sync.click()
    assert wait_until(lambda: w.status.text() == strings.ANKI_WAITING_FOR.format(what="Importing known words"))
    other.finish(ok=True)
    _idle(main, w)
    assert w.status.text() == strings.ANKI_SYNCED.format(moved="+3 words", scanned=3)


def test_a_replace_whose_numbers_moved_ends_its_job_saying_nothing_was_replaced(main, anki, ja_resources_dir):
    """IK-46 (sharpened): the bar's list of jobs never shows the stopped write as a plain "done"."""
    _migaku(ja_resources_dir)
    _choose(main)
    w = _open(main)
    w.btn_replace.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    anki.add(WORDS[3], deck="TheBank")
    first = w.question
    first.yes.click()
    assert wait_until(lambda: any(v.label == strings.ANKI_JOB_REPLACE and v.state == "done"
                                  for v in main.services.registry.snapshot()), 10)
    view = next(v for v in main.services.registry.snapshot() if v.label == strings.ANKI_JOB_REPLACE)
    assert view.message == strings.ANKI_REPLACE_MOVED_JOB
    # The job reads "done" before its result reaches the window, which then asks again: answer the new question
    assert wait_until(lambda: w.question is not first and w.question.isVisible(), 10)
    w.question.no.click()
    assert wait_until(lambda: not w.busy())


def test_a_replace_question_open_across_a_language_switch_writes_only_the_language_it_was_asked_in(
        main, anki, ja_resources_dir):
    """IK-53's shape (row 1's AD1-12): the window holds its write from the click through the question, so a switch
    waits; the Yes replaces the Japanese list it showed, then the window follows to Chinese (nothing written there)."""
    _migaku(ja_resources_dir)
    _choose(main, **{"anki_sync_decks": {"ja": ["TheBank"], "zh": ["中文"]}})
    w = _open(main)
    w.btn_replace.click()
    assert wait_until(lambda: getattr(w, "question", None) is not None and w.question.isVisible())
    main.services.settings.set({"target_language": "zh"})
    assert main.services.settings.flush(5)
    QTest.qWait(100)        # a window, kept on purpose: the switch must not take the question's language
    assert w.language == "ja" and w.question.isVisible(), "the question still speaks of the Japanese list"
    w.question.yes.click()
    _idle(main, w)
    assert wait_until(lambda: w.language == "zh")
    assert [x["dictForm"] for x in _words("ja") if x.get("source") == "AnkiConnect"] == WORDS[:3]
    assert not os.path.exists(_file("zh"))


def test_after_a_choice_was_saved_a_switch_still_saves_its_own_key_alone(main, anki, monkeypatch):
    """Mutant F12 (IK-47): what was saved last is what "unchanged" is measured against, not what the window opened with."""
    _choose(main, **{"anki_sync_fields": {"ja": ["Expression"]}})
    w = _open(main)
    w.box_field1.activated.emit(0)                         # Auto: saved once
    writes = []
    real = main.services.settings.set
    monkeypatch.setattr(main.services.settings, "set", lambda *a, **k: (writes.append((a, sorted(k))), real(*a, **k))[1])
    w.chk_auto.click()
    assert writes == [(({"anki_sync_auto": True},), [])]


# --- round 8 row 45: every press reacts at once ------------------------------------------------------------------- #
def test_a_deck_removed_marks_the_counts_before_anki_is_read_again(main, anki, monkeypatch):
    # A deck's ✕ re-read Anki's counts with nothing painted: a quiet arc now turns over the counts, painted before the
    # read is handed over, until the newest read answers.
    from app.qt import motion
    from tests.qt.press_handover import HandOver

    def counts_marked():
        return any(sp.isVisible() and sp.running for sp in w.deck_list.findChildren(motion.Spinner))
    _choose(main, **{"anki_sync_decks": {"ja": ["TheBank", "Grammar"]}})
    w = _open(main)
    assert wait_until(lambda: w._connected and "Grammar" in w.decks)
    handed = HandOver(monkeypatch, w.deck_list, counts_marked)
    w.remove_deck("Grammar")
    read = handed.at("read_scope")
    assert read.shown and read.painted >= 1
    assert wait_until(lambda: not counts_marked() and w._scope_press is None)


def test_two_scope_reads_keep_the_counts_marked_until_the_newer_answers(main, anki, monkeypatch):
    # P5-A6 (the review's worry): two scope reads one after the other, the older answering first, must not take the
    # counts' mark off while the newer still reads — each read is keyed on its own ask (`_scope_asked`).
    from app import anki_window as AW
    from app.qt import motion

    def counts_marked():
        return any(sp.isVisible() and sp.running for sp in w.deck_list.findChildren(motion.Spinner))
    _choose(main, **{"anki_sync_decks": {"ja": ["TheBank", "Grammar"]}})
    w = _open(main)
    assert wait_until(lambda: w._connected and "Grammar" in w.decks)
    gates, real = [threading.Event(), threading.Event()], AW.read_scope
    asked = []

    def held(*args):
        gate = gates[len(asked)]
        asked.append(args)
        gate.wait(10)
        return real(*args)
    monkeypatch.setattr(AW, "read_scope", held)
    w.remove_deck("Grammar")
    main.services.settings.set({"known_from_anki": ["suspended"], "known_from_anki_chosen": True})   # Settings' pick
    assert wait_until(lambda: len(asked) == 2) and counts_marked()
    gates[0].set()                                        # the older read answers first
    QTest.qWait(200)        # a window, kept on purpose: the older read's answer must not end the newer press
    assert counts_marked() and w._scope_press is not None
    gates[1].set()
    assert wait_until(lambda: not counts_marked() and w._scope_press is None)


def test_b13_a_line_the_session_look_says_from_its_own_thread_reaches_the_bottom_bar(main):
    """B-13 (alpha 3 review): the window's wiring of the session look's lines — `services.say`, a Relay to the
    window's thread, `windows.say_in_bar` — said from the look's own thread, as at the window's start (every other
    test hands `services.say` a list)."""
    import threading
    line = "Anki is open and synced: your phone's reviews are in."
    threads = []
    real = windows.say_in_bar

    def say_in_bar(win, text):
        threads.append(threading.current_thread() is threading.main_thread())
        return real(win, text)
    windows.say_in_bar = say_in_bar
    try:
        said = threading.Thread(target=main.services.say, args=(line,))
        said.start()
        said.join(5)
        assert wait_until(lambda: main.bar_line.full() == line, 3)
    finally:
        windows.say_in_bar = real
    assert threads == [True], "painted on the window's thread (the Relay), never the look's (review F-11)"



# --- FRICTION-SETTINGS UXC 4 (PROVISIONAL): Settings' connection part, in the Anki window -------------------------- #
def test_anki_open_without_ankiconnect_shows_the_add_on_steps_never_isnt_running(main, monkeypatch):
    # Anki on screen, AnkiConnect missing: the window said "Anki isn't running … press ⟳" — the opposite of what the
    # learner sees. Now: the add-on's steps (Settings' and the wizard's one rule, `needs_addon`), and it looks by itself
    from app import ankiconnect_addon
    monkeypatch.setattr(ankiconnect_addon, "running", lambda: True)
    monkeypatch.setattr("urllib.request.urlopen", FakeAnki(offline=True))
    _choose(main)
    w = _open(main)
    assert w.state.text() == strings.ANKI_STATE_CLOSED and w.status.text() != strings.ANKI_CLOSED_LINE
    assert w.addon_steps._want and not w.btn_open_anki.isVisibleTo(w)
    assert w.watch.armed and w.watch.seen is True                      # it checks again by itself


def test_anki_closed_offers_open_anki_which_starts_it_off_the_windows_thread(main, monkeypatch):
    import threading
    from app.connect import open_anki
    monkeypatch.setattr("urllib.request.urlopen", FakeAnki(offline=True))
    calls = []
    monkeypatch.setattr(open_anki, "for_you", lambda settings=None, after=None: (
        calls.append(threading.current_thread() is not threading.main_thread()), True)[1])
    armed = []
    real_arm = QAW.addon_steps.Watch.arm
    monkeypatch.setattr(QAW.addon_steps.Watch, "arm", lambda self, on, seen=None: (armed.append((on, seen)),
                                                                                    real_arm(self, on, seen))[1])
    _choose(main)
    w = _open(main)
    assert w.status.text() == strings.ANKI_CLOSED_LINE and "⟳" not in strings.ANKI_CLOSED_LINE
    assert w.btn_open_anki.isVisibleTo(w) and w.btn_open_anki.toolTip() and not w.addon_steps._want
    assert armed[-1] == (True, False), "it looks again by itself, an Anki opened too"
    w.btn_open_anki.click()
    assert wait_until(lambda: calls == [True], 5)


def test_connected_shows_neither_the_steps_nor_open_anki_and_stops_looking(main, anki):
    _choose(main)
    w = _open(main)
    assert w.state.text() == strings.ANKI_STATE_CONNECTED
    assert not w.addon_steps._want and not w.btn_open_anki.isVisibleTo(w) and not w.watch.armed
