"""The known-word importers and Extract in Qt (W3.4 row 2; `app/qt/importers.py`): every control of the inventory's
§1 and every confirmation of its §2 in the Qt windows, the confirmations' gates, the children's arguments, and the key.

What a wrong answer would cost: the user's known words replaced by a click they didn't confirm, or with numbers the
confirmation didn't state (Migaku's and Jiten's Tk windows asked nothing, or didn't say "replace"); Enter or Esc read
as "yes" on a replace; the Jiten key on a command line, in a log or in settings.json; a Chinese list replaced with
Jiten's Japanese words; Extract replacing a show the library holds; the window frozen while a deck is tokenized (the
child's job); a door that opens nothing.

The children are recorded (`tools.run` stood in for) except where a test names a real child; the decks, the Migaku
export and the texts are the real ones in `tests/Test Resources/`.
"""
import json
import os
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app import anki_db_import, extract, settings_manager
from app.path_utils import get_data_path, get_settings_path, get_user_files_path, read_text
from app.qt import confirm, importers, shell, strings, windows
from app.services import tools
from tests import services_helpers as h
from tests.qt.conftest import wait_until
from tests.qt.test_wiring import problems

RES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Test Resources")
DECK = os.path.join(RES, "ja", "testAnki.apkg")
NEWER_DECK = os.path.join(RES, "ja", "testAnki2.apkg")      # (collection.anki21b: what Anki exports today)
MIGAKU = os.path.join(RES, "ja", "MigakuDb.db")
SECRET = "jiten-secret-key-123"


@pytest.fixture
def main(qapp):
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.show()
    yield win
    win.close()
    services.shutdown(0.5)


class Runs:
    """`tools.run` stood in for: each call recorded; the test plays the child's lines and its end."""

    def __init__(self):
        self.calls = []

    def __call__(self, registry, kind, label, argv, env=None, on_line=None, on_end=None, on_quit="cancel", **_kw):
        call = SimpleNamespace(kind=kind, label=label, argv=list(argv), env=dict(env or {}), on_line=on_line,
                               on_end=on_end, on_quit=on_quit)
        self.calls.append(call)
        return call

    def end(self, code, *lines):
        call = self.calls[-1]
        for line in lines:
            call.on_line(line)
        call.on_end(code)
        QApplication.processEvents()


@pytest.fixture
def runs(monkeypatch):
    r = Runs()
    monkeypatch.setattr(tools, "run", r)
    return r


def _card(w):
    cards = [c for c in w.findChildren(confirm.Confirm) if c.answer is None]
    return cards[-1] if cards else None


def _known(words):
    folder = get_user_files_path("ja")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "KnownWord.json"), "w", encoding="utf-8") as f:
        json.dump({"words": words}, f, ensure_ascii=False)


CURRENT = [{"dictForm": "冒険", "knownStatus": "KNOWN", "hasCard": 1},
           {"dictForm": "旅", "knownStatus": "KNOWN", "source": "GraduatedList"},
           {"dictForm": "えっと", "knownStatus": "IGNORED", "hasCard": 0}]


# --- the doors and the wiring --------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", ["apkg_known", "migaku", "jiten", "extract"])
def test_each_door_opens_its_window_once_and_every_control_is_wired_tipped_and_named(main, name):
    op = next(o for o in windows.OPENERS if o.name == name)
    w = windows.launch(main, op)
    assert w is not None and w.isVisible() and w.windowTitle().endswith("— Surasura")
    assert windows.launch(main, op) is w                      # one of a kind, raised
    found, walked = problems(w)
    assert found == [] and walked >= 2


def test_jitens_door_shows_for_japanese_only(main):
    op = next(o for o in windows.OPENERS if o.name == "jiten")
    assert windows.available(op, {}, "ja") and not windows.available(op, {}, "zh")
    for name in ("apkg_known", "migaku", "extract"):
        o = next(o for o in windows.OPENERS if o.name == name)
        assert windows.available(o, {}, "zh") and o.module is None


# --- .apkg (inv §2) ------------------------------------------------------------------------------------------------ #
def test_the_deck_window_reads_the_deck_on_a_worker_and_shows_its_fields_and_first_notes(main, runs):
    w = importers.open_deck(main)
    assert not w.go.isEnabled() and not w.field.isVisibleTo(w)
    w.path.setText(DECK)
    w.choose(DECK)
    assert w.status.text() == strings.APKG_READING            # the read is a worker's: the window answers at once
    assert wait_until(lambda: w.deck is not None)
    assert w.field.isVisibleTo(w) and w.field.currentText() == w.deck.default
    assert w.sample.toPlainText() == w.deck.samples[w.deck.default]
    assert w.go.isEnabled()
    labels = [l.text() for l in w.findChildren(type(w.status))]
    assert strings.APKG_EVERY_NOTE in labels                  # the tested sentence, kept (inv §2.1 #8)


def test_a_deck_that_isnt_there_is_said_by_the_read_on_a_worker(main, runs, tmp_path):
    """IK-59: the window's thread never looks at the disk; the worker's read says the deck can't be read."""
    from PyQt6.QtCore import QThreadPool
    from app.qt import bridge
    w = importers.open_deck(main)
    before = set(bridge._pending)
    # FLAKES (open: twice on GitHub, its neighbours fast; never here). A red says what the next look needs: whether this
    # read's own answer is owed (the other relays are earlier tests' too: a closed window's answers are dropped and
    # never leave `_pending`), where each worker stands, and the longest the process stood still
    pool = QThreadPool.globalInstance()
    with h.Turns() as turns:
        w.choose(str(tmp_path / "無い.apkg"))
        mine = bridge._pending - before
        assert wait_until(lambda: w.status.text().startswith(strings.IMPORTERS_READ_FAILED.split("{")[0])), (
            f"{w.status.text()!r}, reading {w._reading!r}, "        # (one text: pytest cuts a tuple's short)
            f"pool {pool.activeThreadCount()}/{pool.maxThreadCount()}, "
            f"this read's answer owed: {bool(mine & bridge._pending)}, "
            f"others owed {len([r for r in bridge._pending - mine if not r.dropped])}, "
            f"dropped {len([r for r in bridge._pending if r.dropped])}, "
            f"the ticker's longest stop {turns.longest:.2f} s. The threads:\n{h.where_threads_stand()}")
    assert w.deck is None and not w.go.isEnabled()


def test_the_deck_import_runs_only_after_a_yes_that_names_what_it_adds(main, runs):
    w = importers.open_deck(main)
    w.choose(DECK)
    assert wait_until(lambda: w.deck is not None)
    w.go.click()
    card = _card(w)
    assert card is not None and runs.calls == []
    assert f"{w.deck.notes:,} notes" in card.body.text() and w.deck.default in card.body.text()
    QTest.keyClick(card, Qt.Key.Key_Escape)                   # Esc is No
    QApplication.processEvents()
    assert runs.calls == []
    w.go.click()
    _card(w).yes.click()
    [call] = runs.calls
    assert call.kind == "known-import"
    assert call.argv == ["anki_db_import.py", "--language", "ja", f"--file={DECK}", f"--field={w.deck.default}"]
    assert not w.go.isEnabled()                               # one at a time
    runs.end(0, "Found 40 words in 'Sentence'", anki_db_import.result_line(anki_db_import.Merge(12, 3, 52, None,
                                                                                                  None, False)))
    assert w.status.text() == strings.APKG_DONE.format(added=12, raised=3, total=52)
    assert w.go.isEnabled() and not w.log_button.isVisibleTo(w)


def test_a_busy_or_failed_deck_import_says_why_and_offers_the_log(main, runs):
    w = importers.open_deck(main)
    w.choose(DECK)
    assert wait_until(lambda: w.deck is not None)
    w.start(DECK, w.deck.default, "ja")
    runs.end(5, "Error: Your known words are being updated by Anki known-words sync. Nothing was changed: try again "
                "in a moment.")
    assert w.status.text().startswith(strings.IMPORTERS_FAILED.format(why="Your known words are being updated"))
    assert w.log_button.isVisibleTo(w)


def test_a_file_that_isnt_a_deck_is_said_and_nothing_is_read(main, runs, tmp_path):
    w = importers.open_deck(main)
    text = tmp_path / "本文.txt"
    text.write_text("吾輩は猫である。", encoding="utf-8")
    w.choose(str(text))
    assert w.status.text() == strings.APKG_NOT_A_DECK and w.deck is None and not w.go.isEnabled()


@pytest.mark.parametrize("deck", [DECK, NEWER_DECK], ids=["older format", "newer format"])
def test_the_real_child_imports_a_real_deck_into_known_words(main, deck):
    """End to end: the window's argv through the real runner and the source map (`python app/anki_db_import.py`). Both
    formats Anki exports: the newer one's field names failed to read on the SQLite the program ships, 3.0.0 to 3.0.28."""
    _known(CURRENT)
    w = importers.open_deck(main)
    w.choose(deck)
    assert wait_until(lambda: w.deck is not None)
    w.start(deck, w.deck.default, "ja")
    assert wait_until(lambda: not w.busy(), timeout=120)
    assert w.status.text().startswith(strings.APKG_DONE.split("{")[0]), w.status.text()
    with open(os.path.join(get_user_files_path("ja"), "KnownWord.json"), encoding="utf-8") as f:
        words = json.load(f)["words"]
    assert [x["dictForm"] for x in words[:3]] == ["冒険", "旅", "えっと"] and len(words) > 3
    assert os.listdir(os.path.join(get_user_files_path("ja"), ".trash"))   # the dated backup


# --- Migaku (inv §3) --------------------------------------------------------------------------------------------------- #
def test_copy_puts_the_console_line_on_the_clipboard(main, runs):
    from app import migaku_converter
    w = importers.open_migaku(main)
    w.copy.click()
    assert QApplication.clipboard().text() == migaku_converter.CONSOLE_CODE
    assert w.status.text() == strings.MIGAKU_COPIED


def test_a_migaku_file_is_read_first_then_one_confirmation_with_both_numbers_cancel_the_default(main, runs):
    _known(CURRENT)
    w = importers.open_migaku(main)
    w.read(MIGAKU)
    assert wait_until(lambda: _card(w) is not None)
    card = _card(w)
    from app import importers_view
    plan = importers_view.migaku_plan(MIGAKU, "ja")           # the numbers stated are the plan's (read first)
    assert f"{plan.now:,} → {plan.after:,}" in card.body.text() and plan.now == 2 and plan.after > 2
    assert plan.graduated == 0 and "Graduates" not in card.body.text()   # 旅 is in the export: no "0 … kept" line
    assert plan.ignored == 1 and strings.IGNORED_BACK[0].format(n=1) in card.body.text()   # えっと (IK-50)
    assert "1 word you ignored in Migaku is no longer ignored (the backup keeps it)." in card.body.text()   # IK-2
    # MIGAKU-LIST: known words exist, so it asks add (the action) or replace (its tick); replace is the tick's
    assert card.yes.text() == strings.KNOWN_ASK_ADD and card.check.text() == strings.KNOWN_ASK_REPLACE
    card.check.setChecked(True)
    assert card.yes.text() == strings.MIGAKU_ASK_YES and card.yes.property("kind") == "danger"
    assert card.default is card.no
    QTest.keyClick(card, Qt.Key.Key_Return)                    # Enter = Cancel on a replace
    QApplication.processEvents()
    assert runs.calls == [] and card.answer is False
    w.read(MIGAKU)
    assert wait_until(lambda: _card(w) is not None)
    _card(w).check.setChecked(True)
    _card(w).yes.click()
    [call] = runs.calls
    assert call.kind == "known-import" and call.argv == ["migaku_converter.py", MIGAKU, "--language", "ja",
                                                         "--expect", importers_view.expect_arg(plan)]
    runs.end(0, "Found 10 words", "Conversion complete!")
    assert w.status.text() == strings.MIGAKU_DONE


def test_migakus_question_shows_the_split_and_counts_its_known_words_only(main, runs):
    """MIGAKU-KNOWN (Sonic, 2026-12-04): a Migaku card still learning never counts known. The question says how the
    export splits (Known · still learning or on a card · deleted) and that importing again corrects an earlier
    import's list; the Chinese sample: 16 Known, 15 learning or carded, 2 deleted."""
    main.services.settings.set({"target_language": "zh"})
    w = importers.open_migaku(main)
    assert wait_until(lambda: w.language == "zh")
    w.read(os.path.join(RES, "zh", "MigakuDb.db"))
    assert wait_until(lambda: _card(w) is not None)
    body = _card(w).body.text()
    assert "In Migaku: 16 known · 15 still learning or on a card (not counted) · 2 deleted (skipped)." in body
    assert strings.MIGAKU_KNOWN_ONLY in body
    assert "Known words: 0 → 16." in body


def test_migakus_question_leaves_out_the_split_lines_it_has_nothing_for(main, runs):
    """The real Japanese export has no deleted rows: no "0 deleted" line (IK-44's rule for every count line)."""
    _known(CURRENT)
    w = importers.open_migaku(main)
    w.read(MIGAKU)
    assert wait_until(lambda: _card(w) is not None)
    body = _card(w).body.text()
    assert "In Migaku: 10,098 known · 235 still learning or on a card (not counted)." in body
    assert "deleted" not in body


def test_the_split_line_says_only_what_the_export_has():
    """No word still learning: no learning part and no "importing again" line; Jiten's plan has no split: no line."""
    from app import importers_view, migaku_converter
    plan = importers_view.Plan("p", 5, 0, 5, 0, 0, None, migaku_converter.Split(known=5, learning=0, deleted=0))
    assert importers._split(plan) == "\nIn Migaku: 5 known."
    assert importers._split(importers_view.Plan("p", 5, 0, 5, 0, 0, None)) == ""
    plan = importers_view.Plan("p", 9, 0, 5, 0, 0, None, migaku_converter.Split(known=5, learning=1, deleted=3))
    assert importers._split(plan) == ("\nIn Migaku: 5 known · 1 still learning or on a card (not counted) · 3 deleted "
                                      "(skipped).\n" + strings.MIGAKU_KNOWN_ONLY)


# --- MIGAKU-LIST: Migaku or a list; add or replace, asked only once known words exist ------------------------------ #
LISTS_JA = os.path.join(RES, "ja", "known_lists")
LISTS_ZH = os.path.join(RES, "zh", "known_lists")


def test_with_known_words_add_is_the_action_and_its_numbers_are_the_plans(main, runs):
    """Sonic 2026-12-04: once known words exist the import asks add or replace — add the action (nothing the learner
    has is lost), replace its tick, Cancel the default. Each states its own numbers, read first; the add's child gets
    `--add` and the add's numbers."""
    from app import importers_view
    _known(CURRENT)
    w = importers.open_migaku(main)
    w.read(MIGAKU)
    assert wait_until(lambda: _card(w) is not None)
    card = _card(w)
    plan = importers_view.migaku_plan(MIGAKU, "ja")
    body = card.body.text()
    assert plan.added is not None and plan.added > plan.now == 2
    assert f"Add: known words {plan.now:,} → {plan.added:,}. Every word you know stays." in body
    assert f"Replace: known words {plan.now:,} → {plan.after:,}: words from" in body
    assert strings.MIGAKU_KNOWN_ONLY_CHOICE in body and strings.MIGAKU_KNOWN_ONLY not in body
    assert card.title.text() == strings.KNOWN_ASK_TITLE.format(language=strings.LANGUAGE_NAMES["ja"])
    assert card.yes.property("kind") == "primary" and card.default is card.no and not card.check.isChecked()
    card.yes.click()
    [call] = runs.calls
    assert call.argv == ["migaku_converter.py", MIGAKU, "--language", "ja", "--expect", f"{plan.now},{plan.added}",
                         "--add"]
    runs.end(0, "Conversion complete!")
    assert w.status.text() == strings.KNOWN_ADDED


def test_the_replace_tick_turns_the_action_to_replace_and_back(main, runs):
    _known(CURRENT)
    w = importers.open_migaku(main)
    w.read(os.path.join(LISTS_JA, "known_words.csv"))
    assert wait_until(lambda: _card(w) is not None)
    card = _card(w)
    card.check.setChecked(True)
    assert (card.yes.text(), card.yes.property("kind")) == (strings.MIGAKU_ASK_YES, "danger")
    assert card.yes.accessibleName() == strings.MIGAKU_ASK_YES and card.yes.toolTip() == strings.MIGAKU_ASK_YES_TIP
    card.check.setChecked(False)
    assert (card.yes.text(), card.yes.property("kind")) == (strings.KNOWN_ASK_ADD, "primary")
    card.no.click()
    assert runs.calls == []


def test_with_no_known_words_a_list_is_imported_after_one_question_with_no_choice(main, runs):
    """None yet: nothing to choose — the question names the words and the split, no tick, and the child replaces
    (there is nothing to lose); a Chinese list read in Chinese."""
    main.services.settings.set({"target_language": "zh"})
    w = importers.open_migaku(main)
    assert wait_until(lambda: w.language == "zh")
    path = os.path.join(LISTS_ZH, "known_words.txt")
    w.read(path)
    assert wait_until(lambda: _card(w) is not None)
    card = _card(w)
    assert card.check is None and card.yes.text() == strings.IMPORT_FIRST_YES
    assert card.title.text() == strings.IMPORT_FIRST_TITLE.format(n=5, language=strings.LANGUAGE_NAMES["zh"])
    assert "In the list: 5 words · 2 lines left out (sentences, or not words)." in card.body.text()
    assert "Known words: 0 → 5." in card.body.text()
    card.yes.click()
    [call] = runs.calls
    assert call.argv == ["migaku_converter.py", path, "--language", "zh", "--expect", "0,5,0,0"]


def test_a_list_of_only_sentences_says_there_is_nothing_to_import(main, runs, tmp_path):
    p = tmp_path / "lines.txt"
    p.write_text("今日はいい天気ですね。\nどうしてそんなことを言うの？\n", encoding="utf-8")
    w = importers.open_migaku(main)
    w.read(str(p))
    assert wait_until(lambda: w.status.text() == strings.LIST_EMPTY)
    assert _card(w) is None and runs.calls == []


def test_the_split_line_of_a_list_and_a_sentence_left_out_say_one_and_many():
    from app import importers_view, migaku_converter
    one = importers_view.Plan("p", 1, 0, 1, 0, 0, None, migaku_converter.Split(1, 0, 0, 1), "list")
    assert importers._split(one) == "\nIn the list: 1 word · 1 line left out (a sentence, or not a word)."
    assert importers._split(one._replace(split=migaku_converter.Split(3, 0, 0, 0))) == "\nIn the list: 3 words."
    migaku = importers_view.Plan("p", 5, 0, 5, 0, 0, None, migaku_converter.Split(5, 0, 0, 2), "migaku")
    assert importers._split(migaku) == "\nIn Migaku: 5 known · 2 sentences (left out)."


def test_the_real_child_adds_a_list_chosen_through_the_door(main, monkeypatch):
    """The whole flow as a learner walks it: the door, *Choose a file…*, the question, *Add*, the real child (no
    stand-in), its end on the status line — and the known words hold the list's words beside their own, backed up."""
    _known(CURRENT)
    path = os.path.join(LISTS_JA, "anki_export.tsv")
    monkeypatch.setattr(importers, "_pick_file", lambda *a: path)
    w = windows.launch(main, next(o for o in windows.OPENERS if o.name == "migaku"))
    assert w.windowTitle().startswith(strings.MIGAKU_NAME)
    w.choose.click()
    assert wait_until(lambda: _card(w) is not None)
    _card(w).yes.click()
    assert wait_until(lambda: w.status.text() == strings.KNOWN_ADDED, timeout=120), w.status.text()
    with open(os.path.join(get_user_files_path("ja"), "KnownWord.json"), encoding="utf-8") as f:
        words = json.load(f)["words"]
    assert [x["dictForm"] for x in words] == ["冒険", "旅", "えっと", "食べる", "飲む", "学校", "先生"]
    assert os.listdir(os.path.join(get_user_files_path("ja"), ".trash"))   # the dated backup


def test_a_replace_with_no_dismissed_words_says_no_ignored_line(main, runs):
    """IK-44: the "N words you ignored come back" line only when there are some — never "0 … come back"."""
    _known([w for w in CURRENT if w["knownStatus"] != "IGNORED"])
    w = importers.open_migaku(main)
    w.read(MIGAKU)
    assert wait_until(lambda: _card(w) is not None)
    assert "ignored" not in _card(w).body.text()
    _card(w).no.click()
    j = importers.open_jiten(main)
    j.key.setText(SECRET)
    j.go.click()
    _fetched(runs, [{"wordText": "猫", "state": 5}])
    assert wait_until(lambda: _card(j) is not None)
    body = _card(j).body.text()
    assert "ignored" not in body and "1 word from past Graduates kept" in body
    _card(j).no.click()


def _unreadable_known():
    folder = get_user_files_path("ja")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "KnownWord.json"), "w", encoding="utf-8") as f:
        f.write('{"words": [{"dictForm": "冒険"')


def test_an_unreadable_known_words_file_is_said_before_any_question_or_replace(main, runs):
    """AD2-1: Migaku's and Jiten's plans refuse a known-words file that exists but can't be read — the window says so,
    asks nothing and starts no replace (Jiten's fetched cards are removed)."""
    _unreadable_known()
    w = importers.open_migaku(main)
    w.read(MIGAKU)
    assert wait_until(lambda: w.status.text() == strings.KNOWN_UNREADABLE)
    assert _card(w) is None and runs.calls == []
    j = importers.open_jiten(main)
    j.key.setText(SECRET)
    j.go.click()
    folder = os.path.dirname(runs.calls[-1].argv[-1])
    _fetched(runs, [{"wordText": "猫", "state": 5}])
    assert wait_until(lambda: j.status.text() == strings.KNOWN_UNREADABLE)
    assert _card(j) is None and len(runs.calls) == 1 and not os.path.exists(folder)


def test_a_language_switch_drops_an_open_replace_question_and_never_replaces_the_other_language(main, runs):
    """AD2-5: the question named one language's numbers; a switch to the other drops it, unanswered — a Yes could
    never replace the Chinese known words under the Japanese numbers."""
    _known(CURRENT)
    w = importers.open_migaku(main)
    w.read(MIGAKU)
    assert wait_until(lambda: _card(w) is not None)
    card = _card(w)
    main.services.settings.set({"target_language": "zh"})
    assert wait_until(lambda: w.language == "zh")
    assert card.answer is False and _card(w) is None
    card.yes.click()                                          # a click on the dropped card does nothing
    QApplication.processEvents()
    assert runs.calls == []


def test_a_plan_read_for_one_language_is_never_asked_in_the_other(main, runs, monkeypatch):
    """AD2-5: the export was read for Japanese; the switch landed before the answer — it asks nothing."""
    _known(CURRENT)
    from app import importers_view
    plans = []

    def run_in_worker(fn, *a, then=None, failed=None, pressed=False):
        if getattr(fn, "__self__", None) is main.services:   # (the window's own language switch: same bridge, W3.2)
            return fn(*a)
        plans.append((fn(*a), then))
    monkeypatch.setattr(importers.bridge, "run_in_worker", run_in_worker)
    w = importers.open_migaku(main)
    w.read(MIGAKU)
    main.services.settings.set({"target_language": "zh"})
    assert wait_until(lambda: w.language == "zh")
    [(plan, then)] = plans
    then(plan)                                                # the Japanese answer lands now
    assert _card(w) is None and runs.calls == []
    assert isinstance(plan, importers_view.Plan)


def test_a_language_switch_drops_the_deck_question_and_the_import_names_the_language_asked(main, runs):
    """AD2-5: the deck window's question too; and a Yes starts the child in the language it was asked in."""
    w = importers.open_deck(main)
    w.choose(DECK)
    assert wait_until(lambda: w.deck is not None)
    w.go.click()
    card = _card(w)
    main.services.settings.set({"target_language": "zh"})
    assert wait_until(lambda: w.language == "zh")
    assert card.answer is False and runs.calls == []
    w.start(DECK, w.deck.default, "ja")
    assert runs.calls[-1].argv[:3] == ["anki_db_import.py", "--language", "ja"]


def test_a_language_switch_drops_jitens_question_and_its_fetched_cards(main, runs):
    _known(CURRENT)
    j = importers.open_jiten(main)
    j.key.setText(SECRET)
    j.go.click()
    folder = os.path.dirname(runs.calls[-1].argv[-1])
    _fetched(runs, [{"wordText": "猫", "state": 5}])
    assert wait_until(lambda: _card(j) is not None)
    card = _card(j)
    main.services.settings.set({"target_language": "zh"})
    assert wait_until(lambda: j.language == "zh")
    assert card.answer is False and len(runs.calls) == 1 and not os.path.exists(folder)


def test_a_replace_whose_numbers_moved_reads_again_and_asks_again(main, runs):
    """IK-56: the child found the known words changed since the yes (a sync appended words) and wrote nothing; the
    window says so, reads again and asks with the numbers as they are now."""
    _known(CURRENT)
    from app import anki_sync
    w = importers.open_migaku(main)
    w.read(MIGAKU)
    assert wait_until(lambda: _card(w) is not None)
    _card(w).yes.click()
    runs.end(anki_sync.EXIT_CHANGED, "Error: Your known words changed since you confirmed, so nothing was replaced.")
    assert wait_until(lambda: _card(w) is not None)
    assert len(runs.calls) == 1 and strings.KNOWN_CHANGED == w.status.text()
    j = importers.open_jiten(main)
    j.key.setText(SECRET)
    j.go.click()
    folder = os.path.dirname(runs.calls[-1].argv[-1])
    _fetched(runs, [{"wordText": "猫", "state": 5}])
    assert wait_until(lambda: _card(j) is not None)
    _card(j).yes.click()
    runs.end(anki_sync.EXIT_CHANGED, "Error: Your known words changed since you confirmed, so nothing was replaced.")
    assert wait_until(lambda: _card(j) is not None)             # asked again from the same fetched cards
    assert os.path.exists(folder) and len(runs.calls) == 3
    _card(j).no.click()
    assert not os.path.exists(folder)


def test_jitens_replace_whose_numbers_moved_ends_its_own_write_once(main, runs):
    """IK-56's Jiten path ended the replace's write twice (once itself, once through the re-read): with another write
    of the window's still running, the window read as idle, and a question could open over that write."""
    from app import anki_sync
    _known(CURRENT)
    j = importers.open_jiten(main)
    j.key.setText(SECRET)
    j.go.click()
    _fetched(runs, [{"wordText": "猫", "state": 5}])
    assert wait_until(lambda: _card(j) is not None)
    _card(j).yes.click()
    assert j.busy()
    j.begin_write()                                             # another write of the window's, still running
    runs.end(anki_sync.EXIT_CHANGED, "Error: Your known words changed since you confirmed, so nothing was replaced.")
    assert j.busy(), "only the replace's own write ended"
    j.end_write()
    assert not j.busy()


def test_each_question_names_its_language(main, runs):
    """IK-53: a question never says which list it writes; now its title names it (日本語 / 中文), and the deck's says
    that words still being learned become known."""
    _known(CURRENT)
    w = importers.open_migaku(main)
    w.read(MIGAKU)
    assert wait_until(lambda: _card(w) is not None)
    assert strings.LANGUAGE_NAMES["ja"] in _card(w).accessibleName()
    _card(w).no.click()
    d = importers.open_deck(main)
    d.choose(DECK)
    assert wait_until(lambda: d.deck is not None)
    d.go.click()
    assert strings.LANGUAGE_NAMES["ja"] in _card(d).accessibleName() and "still learning" in _card(d).body.text()


def test_choose_a_file_asks_too(main, runs, monkeypatch):
    """The Tk window's *Select File Manually…* replaced the known words with no question at all (inv §3.9)."""
    _known(CURRENT)
    monkeypatch.setattr(importers, "_pick_file", lambda *a: MIGAKU)
    w = importers.open_migaku(main)
    w.choose.click()
    assert wait_until(lambda: _card(w) is not None)
    assert runs.calls == []


def test_find_it_for_me_says_what_it_found(main, runs, tmp_path):
    import sqlite3
    w = importers.open_migaku(main)
    w.find_it(str(tmp_path))
    assert wait_until(lambda: w.status.text() == strings.MIGAKU_NO_DB)
    sqlite3.connect(tmp_path / "other.db").close()
    w.find_it(str(tmp_path))
    assert wait_until(lambda: w.status.text() == strings.MIGAKU_NOT_MIGAKU)
    import shutil
    shutil.copy2(MIGAKU, tmp_path / "MigakuDb.db")
    w.find_it(str(tmp_path))
    assert wait_until(lambda: _card(w) is not None) and runs.calls == []


def test_find_it_pressed_three_times_looks_once_asks_once_and_replaces_once(main, runs, tmp_path, monkeypatch):
    """Alpha 6 (one import ran three times): *Find it* had no press of its own, so three presses read the export three
    times and stacked three questions, and each Yes replaced the known words again. Now *Find it* and *Choose…* are one
    press (`migaku:read`): a press while it looks or reads does nothing, *Choose…* opens no picker, one question."""
    import shutil
    _known(CURRENT)
    shutil.copy2(MIGAKU, tmp_path / "MigakuDb.db")
    picked = []
    monkeypatch.setattr(importers, "_pick_file", lambda *a: picked.append(a) or MIGAKU)
    looks = []
    real = importers.importers_view.find_migaku
    monkeypatch.setattr(importers.importers_view, "find_migaku", lambda folder=None: looks.append(folder) or real(folder))
    w = importers.open_migaku(main)
    for _ in range(3):
        w.find_it(str(tmp_path))
        w.choose.click()
    assert wait_until(lambda: _card(w) is not None)
    QApplication.processEvents()
    assert len(looks) == 1 and picked == []
    assert len([c for c in w.findChildren(confirm.Confirm) if c.answer is None]) == 1
    _card(w).check.setChecked(True)                           # replace (the tick), as the press asked before MIGAKU-LIST
    _card(w).yes.click()
    assert len(runs.calls) == 1 and runs.calls[0].argv[:2] == ["migaku_converter.py", str(tmp_path / "MigakuDb.db")]
    w.find_it(str(tmp_path))                                  # a press while the replace runs: nothing (and disabled)
    assert not w.find.isEnabled() and len(looks) == 1
    runs.end(0, "Conversion complete!")
    assert w.status.text() == strings.MIGAKU_DONE and len(runs.calls) == 1 and _card(w) is None


def test_a_find_it_press_while_the_found_export_is_read_reads_nothing_more(main, runs, tmp_path, monkeypatch):
    """The look and the read are one press: once the export is found and its words are being read, a press still does
    nothing (no second look, no second read)."""
    import shutil
    import threading
    from app import importers_view
    _known(CURRENT)
    shutil.copy2(MIGAKU, tmp_path / "MigakuDb.db")
    reading, go, reads, looks = threading.Event(), threading.Event(), [], []
    real_plan, real_find = importers_view.migaku_plan, importers_view.find_migaku

    def slow_plan(path, language):
        reads.append(path)
        reading.set()
        go.wait(10)
        return real_plan(path, language)
    monkeypatch.setattr(importers_view, "migaku_plan", slow_plan)
    monkeypatch.setattr(importers_view, "find_migaku", lambda folder=None: looks.append(folder) or real_find(folder))
    w = importers.open_migaku(main)
    w.find_it(str(tmp_path))
    assert wait_until(lambda: reading.is_set())
    w.find_it(str(tmp_path))
    w.choose.click()
    go.set()
    assert wait_until(lambda: _card(w) is not None)
    QApplication.processEvents()
    assert len(looks) == 1 and len(reads) == 1


def test_a_newer_migaku_question_drops_the_open_one_and_a_plan_read_during_a_replace_is_never_asked(main, runs):
    """The one-question rule (`ToolWindow.ask`), for reads already under way: the newer question stands and the older
    is answered No with no callback (one Yes, one replace); a plan whose read ends while a replace runs asks nothing —
    the replace moves its numbers (the window reads again if it must, IK-56)."""
    from app import importers_view
    _known(CURRENT)
    w = importers.open_migaku(main)
    plan = importers_view.migaku_plan(MIGAKU, "ja")
    w._ask(plan, "ja")
    first = _card(w)
    w._ask(plan, "ja")
    second = _card(w)
    assert first is not None and second is not None and first is not second
    assert first.answer is False and second.answer is None
    second.yes.click()
    assert len(runs.calls) == 1 and w.busy()
    w._ask(plan, "ja")
    assert _card(w) is None and len(runs.calls) == 1
    runs.end(0, "Conversion complete!")
    assert len(runs.calls) == 1 and _card(w) is None


def test_the_deck_windows_question_is_one_at_a_time_too(main, runs):
    """The rule is every importer window's (`ToolWindow.ask`), so the deck's keeps it: a second Import press drops the
    first question; a question asked while its import runs never opens."""
    d = importers.open_deck(main)
    d.choose(DECK)
    assert wait_until(lambda: d.deck is not None)
    d.go.click()
    first = _card(d)
    d._ask()
    assert first.answer is False and _card(d) is not first and _card(d) is not None
    _card(d).yes.click()
    assert len(runs.calls) == 1 and d.busy()
    assert d.ask("t", "b", "yes", "tip", on_answer=lambda yes: None) is None and _card(d) is None


def test_a_db_that_isnt_migakus_is_said_and_nothing_asked(main, runs, tmp_path):
    import sqlite3
    other = tmp_path / "other.db"
    sqlite3.connect(other).close()
    w = importers.open_migaku(main)
    w.read(str(other))
    assert wait_until(lambda: w.status.text() == strings.MIGAKU_NOT_A_DB)
    assert _card(w) is None


def test_a_failed_migaku_import_says_why(main, runs):
    w = importers.open_migaku(main)
    w.start(MIGAKU, "ja")
    runs.end(1, "Error: could not back up your current known words, so nothing was changed (disk full).")
    assert "could not back up" in w.status.text() and w.log_button.isVisibleTo(w)


# --- Jiten (inv §4) -------------------------------------------------------------------------------------------------- #
def _fetched(runs, cards):
    """Play step 1's child: it keeps `cards` where the window asked (its `--save-cards` path, in the window's own
    folder), and exits 0. Never the last run's last word whatever the run: a replace's is its `--expect` numbers, and a
    file named `2,10000,0,1` (these cards) turned up in three copies' roots, the folder a test run starts in."""
    argv = runs.calls[-1].argv if runs.calls else []
    assert "--save-cards" in argv, f"the last run is no fetch, so there is nowhere the window asked: {argv}"
    path = argv[argv.index("--save-cards") + 1]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cards, f, ensure_ascii=False)
    runs.end(0, f"Fetched {len(cards)} cards; nothing changed yet.")


def test_playing_the_fetch_after_a_replace_writes_nothing_into_the_folder_the_run_started_in(runs, tmp_path,
                                                                                               monkeypatch):
    # The stray `2,10000,0,1` file: `_fetched` took the last run's last word for the cards' path, and when the last
    # run was a replace (the fetch not started yet) that word is its `--expect` numbers, a bare relative name.
    monkeypatch.chdir(tmp_path)
    runs.calls.append(SimpleNamespace(argv=["migaku_converter.py", MIGAKU, "--language", "ja", "--expect",
                                            "2,10000,0,1"], on_line=None, on_end=None))
    with pytest.raises(AssertionError, match="no fetch"):
        _fetched(runs, [{"wordText": "猫", "state": 5}])
    assert os.listdir(tmp_path) == []


def test_jiten_fetches_first_with_the_key_in_the_environment_only_then_asks_with_both_numbers(main, runs):
    _known(CURRENT)
    w = importers.open_jiten(main)
    assert not w.go.isEnabled()
    w.key.setText(SECRET)
    assert w.key.echoMode() == w.key.EchoMode.Password
    w.go.click()
    [fetch] = runs.calls
    assert fetch.kind == "known-import" and fetch.argv[:4] == ["jiten_converter.py", "--language", "ja",
                                                               "--save-cards"]
    assert not any(SECRET in a for a in fetch.argv) and SECRET not in fetch.label
    from app import jiten_converter
    assert fetch.env == {jiten_converter.API_KEY_ENV: SECRET}
    folder = os.path.dirname(fetch.argv[-1])
    _fetched(runs, [{"wordText": "猫", "state": 5}, {"wordText": "犬", "state": 2}])
    assert wait_until(lambda: _card(w) is not None)
    card = _card(w)
    assert "2 → 2" in card.body.text()
    assert "1 word from past Graduates kept" in card.body.text()
    assert "1 word you ignored in Migaku is no longer ignored (the backup keeps it)" in card.body.text()   # IK-2
    assert card.default is card.no and len(runs.calls) == 1   # nothing replaced before the yes
    card.yes.click()
    replace = runs.calls[-1]
    assert replace.argv == ["jiten_converter.py", "--language", "ja", "--cards", os.path.join(folder, "cards.json"),
                            "--expect", "2,2,1,1"]
    assert replace.env == {}                                  # step 2 needs no key
    runs.end(0, "Conversion complete!")
    assert w.status.text() == strings.JITEN_DONE
    assert not os.path.exists(folder)                         # the fetched cards removed once the replace ended
    assert SECRET not in w.status.text()


def test_jitens_cancel_replaces_nothing_and_removes_the_fetched_cards(main, runs):
    _known(CURRENT)
    w = importers.open_jiten(main)
    w.key.setText(SECRET)
    w.fetch()
    folder = os.path.dirname(runs.calls[-1].argv[-1])
    _fetched(runs, [{"wordText": "猫", "state": 5}])
    assert wait_until(lambda: _card(w) is not None)
    QTest.keyClick(_card(w), Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert len(runs.calls) == 1 and not os.path.exists(folder)


def test_the_key_is_never_saved_and_never_in_the_log(main, monkeypatch, tmp_path):
    """A real child for step 1, its fetch sent to a dead loopback proxy (never the network): the key reaches it through
    the environment, and neither settings.json nor the tool's log holds it."""
    import app.jiten_converter as jc
    w = importers.open_jiten(main)
    w.key.setText(SECRET)
    w.show_key.setChecked(True)
    assert w.key.echoMode() == w.key.EchoMode.Normal
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")      # refused at once: the child can't reach Jiten
    monkeypatch.setenv("https_proxy", "http://127.0.0.1:9")
    w.fetch()
    assert wait_until(lambda: not w.busy(), timeout=60)
    with open(tools.log_path("known-import"), encoding="utf-8") as f:
        log = f.read()
    assert SECRET not in log and "Fetching vocabulary" in log
    path = get_settings_path()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            assert SECRET not in f.read()
    assert jc.API_KEY_ENV not in os.environ
    w.close()
    assert w.key.text() == ""


@pytest.mark.parametrize("code", [0, 1])
def test_jitens_fetched_cards_never_outlive_a_window_closed_during_the_fetch(main, runs, code):
    """AD2-8: the window closed while the child fetched — its folder (the user's whole Jiten vocabulary) is removed
    when the child ends, whatever its end."""
    j = importers.open_jiten(main)
    j.key.setText(SECRET)
    j.go.click()
    cards = runs.calls[-1].argv[-1]
    j.close()
    os.makedirs(os.path.dirname(cards), exist_ok=True)       # the child writes its cards after the close
    _fetched(runs, [{"wordText": "猫", "state": 5}]) if code == 0 else runs.end(1, "Error: Invalid API key.")
    assert not os.path.exists(os.path.dirname(cards))


def test_jitens_fetched_cards_go_with_a_window_destroyed_without_a_close(main, runs):
    """The app quitting with the question open destroys the window with its main window (no closeEvent): the cards
    (the user's whole Jiten vocabulary) go with it, never left in the temp folder."""
    from PyQt6.QtCore import QCoreApplication, QEvent
    j = importers.open_jiten(main)
    j.key.setText(SECRET)
    j.go.click()
    folder = os.path.dirname(runs.calls[-1].argv[-1])
    _fetched(runs, [{"wordText": "猫", "state": 5}])
    assert wait_until(lambda: _card(j) is not None) and os.path.exists(folder)
    j.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    QApplication.processEvents()
    assert not os.path.exists(folder)


def test_a_failed_fetch_removes_its_folder(main, runs):
    j = importers.open_jiten(main)
    j.key.setText(SECRET)
    j.go.click()
    folder = os.path.dirname(runs.calls[-1].argv[-1])
    runs.end(1, "Error: Invalid API key.")
    assert not os.path.exists(folder)


def test_every_writing_child_is_waited_for_at_quit_and_the_fetch_is_not(main, runs, tmp_path):
    """AD2-9: quitting cut a child wherever it was — Extract between its copy and the store's insert, a replace after
    its backup. The writers now finish (the window waits, as for an Anki write); Jiten's fetch only reads: cancelled."""
    _known(CURRENT)
    importers.open_deck(main).start(DECK, "Sentence", "ja")
    importers.open_migaku(main).start(MIGAKU, "ja")
    j = importers.open_jiten(main)
    j.key.setText(SECRET)
    j.fetch()
    fetch = runs.calls[-1]
    j._folder = os.path.dirname(fetch.argv[-1])
    j.replace(fetch.argv[-1])
    e = importers.open_extract(main)
    e.path.setText(_text(tmp_path))
    e.start("旅")
    assert [c.on_quit for c in runs.calls] == ["wait", "wait", "cancel", "wait", "wait"]
    for call in runs.calls:                                   # every child ends: nothing left in the temp folder
        call.on_end(1)
    QApplication.processEvents()
    assert not os.path.exists(j._folder or os.path.dirname(fetch.argv[-1]))


def test_an_import_that_wrote_tells_the_known_words_count_and_one_that_failed_does_not(main, runs, monkeypatch):
    """IK-54: after a replace the bar's known-words count went stale until the next sync."""
    told = []
    monkeypatch.setattr(main.services, "automation", SimpleNamespace(known_changed=lambda: told.append(1)))
    _known(CURRENT)
    m = importers.open_migaku(main)
    m.start(MIGAKU, "ja")
    runs.end(1, "Error: the database could not be read.")
    assert told == []
    m.start(MIGAKU, "ja")
    runs.end(0, "Conversion complete!")
    d = importers.open_deck(main)
    d.start(DECK, "Sentence", "ja")
    runs.end(0, anki_db_import.result_line(anki_db_import.Merge(0, 0, 52, None, None, False)))   # nothing new
    d.start(DECK, "Sentence", "ja")
    runs.end(0, anki_db_import.result_line(anki_db_import.Merge(12, 3, 52, None, None, False)))
    j = importers.open_jiten(main)
    j.replace(os.path.join(str(get_user_files_path("ja")), "cards.json"))
    runs.end(0, "Conversion complete!")
    assert told == [1, 1, 1]


def test_an_import_waiting_its_turn_says_so_until_it_runs(main, tmp_path):
    """IK-58: a known-words import waits behind a sync (one known-words writer at a time); its line said "Working…"
    while it only waited. Now it says what runs first, then that it works once it runs (the real registry)."""
    registry = main.services.registry
    sync = registry.submit("anki-sync", "Updating known words from Anki", start=lambda job: None)
    w = importers.open_migaku(main)
    job = w.start(str(tmp_path / "無い.db"), "ja")
    assert wait_until(lambda: w.status.text() == strings.IMPORTERS_WAITING_FOR.format(
        what="Updating known words from Anki"))
    sync.finish(ok=True)
    assert wait_until(lambda: w.status.text() != strings.IMPORTERS_WAITING_FOR.format(
        what="Updating known words from Anki"))
    assert job.wait(60) and wait_until(lambda: not w.busy(), timeout=30)


def test_jiten_is_off_for_chinese_and_follows_the_main_windows_language(main, runs):
    w = importers.open_jiten(main)
    w.key.setText(SECRET)
    assert w.go.isEnabled()
    main.services.settings.set({"target_language": "zh"})
    assert wait_until(lambda: w.language == "zh")
    assert not w.go.isEnabled() and w.status.text() == strings.JITEN_JAPANESE_ONLY
    assert w.fetch() is None and runs.calls == []


def test_a_rejected_key_says_so(main, runs):
    w = importers.open_jiten(main)
    w.key.setText("bad")
    w.fetch()
    runs.end(1, "Fetching vocabulary from Jiten API...", "Error: Invalid API key. Please check your API key and try "
                                                         "again.")
    assert "Invalid API key" in w.status.text() and len(runs.calls) == 1


# --- Extract (inv §1) ------------------------------------------------------------------------------------------------ #
def _text(tmp_path, name="旅の記録.txt"):
    with open(os.path.join(RES, "ja", "context_test.txt"), encoding="utf-8") as f:
        body = f.read()
    path = tmp_path / name
    path.write_text(body * 4, encoding="utf-8")
    return str(path)


def test_extract_offers_the_files_name_and_its_split_options(main, runs, tmp_path):
    w = importers.open_extract(main)
    src = _text(tmp_path)
    w.path.setText(src)
    w.choose(src)
    assert w.name.text() == "旅の記録"
    assert w.split_box.isVisibleTo(w) and w.group_box.isVisibleTo(w) and not w.deck_box.isVisibleTo(w)
    assert w.by_length.isChecked() and w.value.text() == str(settings_manager.load_settings().get("split_length",
                                                                                                    1500))
    w.by_pattern.setChecked(True)
    assert w.value.text() == extract.DEFAULT_DELIMITER
    w.by_length.setChecked(True)
    assert w.value.text().isdigit()
    assert not w.parts.isEnabled()
    w.group.setChecked(True)
    assert w.parts.isEnabled() and w.parts.value() == extract.DEFAULT_PARTS
    assert [w.section.itemText(i) for i in range(w.section.count())] == ["Current", "Soon", "Goal"]
    assert w.go.isEnabled()


def test_extract_checks_the_name_and_starts_the_child_with_the_section_chosen(main, runs, tmp_path):
    w = importers.open_extract(main)
    src = _text(tmp_path)
    w.path.setText(src)
    w.choose(src)
    w.section.setCurrentIndex(1)
    w.group.setChecked(True)
    w.parts.setValue(3)
    w.go.click()
    assert wait_until(lambda: runs.calls)
    [call] = runs.calls
    assert call.kind == "extract"
    assert call.argv == ["extract.py", "--language", "ja", f"--file={src}", "--name=旅の記録", "--section", "soon",
                         "--split", "length", f"--value={w.value.text()}", "--parts", "3"]
    runs.end(0, "Saving 4 parts", extract.result_line(extract.Result(0, 4, "旅の記録", "soon", True, None)))
    assert w.status.text() == strings.EXTRACT_DONE.format(parts=4, section="Soon", name="旅の記録")


def test_a_taken_name_starts_nothing_and_fills_in_the_free_one(main, runs, tmp_path):
    os.makedirs(os.path.join(get_data_path("ja"), "Processed", "旅の記録"))
    w = importers.open_extract(main)
    src = _text(tmp_path)
    w.path.setText(src)
    w.choose(src)
    w.go.click()
    assert wait_until(lambda: w.name.text() == "旅の記録 2")
    assert runs.calls == []
    assert w.status.text() == strings.EXTRACT_TAKEN.format(name="旅の記録", proposal="旅の記録 2")


def test_a_bad_length_or_name_starts_nothing(main, runs, tmp_path):
    w = importers.open_extract(main)
    src = _text(tmp_path)
    w.path.setText(src)
    w.choose(src)
    w.value.setText("0")
    w.go.click()
    assert w.status.text() == strings.EXTRACT_FAULTS["length"] and runs.calls == []
    w.value.setText("800")
    w.name.setText("..")
    w.go.click()
    assert wait_until(lambda: w.status.text() == strings.EXTRACT_BAD_NAME) and runs.calls == []


def test_a_deck_needs_its_field_and_the_tick_and_never_groups(main, runs):
    w = importers.open_extract(main)
    w.path.setText(DECK)
    w.choose(DECK)
    assert wait_until(lambda: w.deck is not None)
    assert w.deck_box.isVisibleTo(w) and not w.group_box.isVisibleTo(w) and not w.split_box.isVisibleTo(w)
    if not w.field.currentText():
        w.field.setCurrentIndex(0)
    assert not w.go.isEnabled()                               # the "I understand" gate (inv §1.4)
    w.understand.setChecked(True)
    assert w.go.isEnabled()
    w.go.click()
    assert wait_until(lambda: runs.calls)
    assert runs.calls[0].argv[-1] == f"--field={w.field.currentText()}" and "--parts" not in runs.calls[0].argv


@pytest.mark.parametrize("result, line", [
    (extract.Result(3, 4, "旅", "goal", False, "store"),
     strings.EXTRACT_PROCESSED_ONLY.format(parts=4, name="旅", section="Goal")),
    (extract.Result(1, 0, "旅", "now", False, "empty"), strings.EXTRACT_EMPTY),
])
def test_extracts_other_ends_are_said(main, runs, tmp_path, result, line):
    w = importers.open_extract(main)
    w.path.setText(_text(tmp_path))
    w.start("旅")
    runs.end(result.code, extract.result_line(result))
    assert w.status.text() == line


def test_extract_is_off_while_its_name_is_checked_and_runs_what_was_clicked(main, runs, tmp_path, monkeypatch):
    """AD2-6: a second click while the name is checked started a second child; an edit during the check ran the new
    file under the name checked for the old one. Now the button is off until the answer, and the answer runs the
    file, split, section and language of the click."""
    checks = []
    monkeypatch.setattr(importers.bridge, "run_in_worker",
                        lambda fn, *a, then=None, failed=None, pressed=False: checks.append((fn(*a), then)))
    w = importers.open_extract(main)
    src = _text(tmp_path)
    w.path.setText(src)
    w.choose(src)
    w.section.setCurrentIndex(1)
    w.go.click()
    assert not w.go.isEnabled() and w.busy()
    w.go.click()
    assert len(checks) == 1
    w.path.setText(_text(tmp_path, "別の本.txt"))
    w.section.setCurrentIndex(2)
    [(answer, then)] = checks
    then(answer)
    [call] = runs.calls
    assert f"--file={src}" in call.argv and call.argv[call.argv.index("--section") + 1] == "soon"


def test_extract_glues_every_value_to_its_option(main, runs, tmp_path):
    """AD2-7: a value starting with a dash (a --- chapter rule, a -draft name) reaches the child as a value."""
    w = importers.open_extract(main)
    src = _text(tmp_path)
    w.path.setText(src)
    w.choose(src)
    w.by_pattern.setChecked(True)
    w.value.setText("---")
    w.name.setText("-draft")
    w.start("-draft")
    argv = runs.calls[-1].argv
    assert "--value=---" in argv and "--name=-draft" in argv and f"--file={src}" in argv


def test_a_chinese_extract_runs_in_chinese_with_the_section_chosen(main, runs, tmp_path):
    """AD2-12: the windows ran on Japanese data only; a Chinese file through the Chinese window names zh to the child."""
    main.services.settings.set({"target_language": "zh"})
    w = importers.open_extract(main)
    assert wait_until(lambda: w.language == "zh")
    src = tmp_path / "夜市.txt"
    with open(os.path.join(RES, "zh", "chinese_text_1.txt"), encoding="utf-8") as f:
        src.write_text(f.read() * 3, encoding="utf-8")
    w.path.setText(str(src))
    w.choose(str(src))
    assert w.name.text() == "夜市"
    w.section.setCurrentIndex(2)
    w.go.click()
    assert wait_until(lambda: runs.calls)
    argv = runs.calls[0].argv
    assert argv[1:3] == ["--language", "zh"] and "--name=夜市" in argv and argv[argv.index("--section") + 1] == "goal"


def test_the_real_extract_child_adds_its_parts_to_the_library(main, tmp_path, monkeypatch):
    from tests.test_library_store_support import library, write_manifest
    monkeypatch.setenv(extract.NO_HELPER_ENV, "1")      # the child's detached helper would outlive this test's folders
    from app import library_store as ls
    data_dir, user_files_dir, doc = library("ja", shows=1, episodes=2, loose=0)
    write_manifest(user_files_dir, doc)
    assert ls.maintain("ja", data_dir, user_files_dir) == ls.EXIT_DONE
    w = importers.open_extract(main)
    src = _text(tmp_path)
    w.path.setText(src)
    w.choose(src)
    w.section.setCurrentIndex(2)
    w.value.setText("400")
    w.go.click()
    assert wait_until(lambda: w.busy(), timeout=10)
    assert wait_until(lambda: not w.busy(), timeout=120)
    assert w.status.text().startswith("Extracted") and "Goal" in w.status.text(), w.status.text()
    store = ls.open_store("ja", data_dir, user_files_dir)
    try:
        assert any(e["physical_path"].startswith(f"{ls.CONTENT_FOLDER}/旅の記録/")      # SRC K3: every new copy in Library
                   for _i, e, _a in store.ordered("goal"))
    finally:
        store.close()


def test_the_real_extract_child_adds_a_newer_decks_field_to_the_library(main, monkeypatch):
    from tests.test_library_store_support import library, write_manifest
    monkeypatch.setenv(extract.NO_HELPER_ENV, "1")      # the child's detached helper would outlive this test's folders
    from app import library_store as ls
    data_dir, user_files_dir, doc = library("ja", shows=1, episodes=2, loose=0)
    write_manifest(user_files_dir, doc)
    assert ls.maintain("ja", data_dir, user_files_dir) == ls.EXIT_DONE
    w = importers.open_extract(main)
    w.path.setText(NEWER_DECK)
    w.choose(NEWER_DECK)
    assert wait_until(lambda: w.deck is not None)
    w.field.setCurrentText("front")
    w.understand.setChecked(True)
    w.go.click()
    assert wait_until(lambda: w.busy(), timeout=10)
    assert wait_until(lambda: not w.busy(), timeout=120)
    assert w.status.text().startswith("Extracted"), w.status.text()
    texts = [read_text(os.path.join(folder, name), "ja") for folder, _d, names in os.walk(data_dir)
             for name in names if name.endswith(".txt")]
    assert any("ぶらぶら" in text for text in texts), "the deck's front field is a text of the library"


def test_a_disabled_primary_button_looks_disabled(main):
    """The capture showed Extract looking live with the "I understand" tick off: the primary rule outranked the plain
    `:disabled` one. A disabled primary now paints on the raised ground, not the iris."""
    w = importers.open_extract(main)
    w.resize(640, 320)
    QApplication.processEvents()

    def middle(b):
        img = b.grab().toImage()
        return img.pixelColor(img.width() // 2, 3).name()
    w.go.setEnabled(True)
    live = middle(w.go)
    w.go.setEnabled(False)
    assert middle(w.go) != live


def test_an_export_with_no_words_for_this_language_asks_nothing(main, runs, tmp_path):
    import sqlite3
    db = tmp_path / "migaku.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE WordList (dictForm, language, knownStatus)")
    c.execute("INSERT INTO WordList VALUES ('学习', 'zh', 'KNOWN')")
    c.commit()
    c.close()
    w = importers.open_migaku(main)
    w.read(str(db))
    assert wait_until(lambda: w.status.text() == strings.MIGAKU_EMPTY)
    assert _card(w) is None and runs.calls == []


def test_an_empty_jiten_account_asks_nothing_and_removes_the_fetched_cards(main, runs):
    w = importers.open_jiten(main)
    w.key.setText(SECRET)
    w.fetch()
    folder = os.path.dirname(runs.calls[-1].argv[-1])
    _fetched(runs, [])
    assert wait_until(lambda: w.status.text() == strings.JITEN_EMPTY)
    assert _card(w) is None and not os.path.exists(folder) and len(runs.calls) == 1


def test_a_deck_read_that_lands_after_another_choice_is_dropped(main, runs, tmp_path):
    w = importers.open_deck(main)
    landed = []                                                 # the deck's read came back (read or failed)
    read, unread = w._read, w._unread
    w._read = lambda path, deck: (landed.append(path), read(path, deck))
    w._unread = lambda path, error: (landed.append(path), unread(path, error))
    w.choose(DECK)
    text = tmp_path / "本文.txt"
    text.write_text("吾輩は猫である。", encoding="utf-8")
    w.choose(str(text))                                         # chosen before the deck's read came back
    assert wait_until(lambda: landed == [DECK], 10)             # waited for, never a fixed pause (tests/FLAKES.md)
    assert w.deck is None and not w.go.isEnabled() and w.status.text() == strings.APKG_NOT_A_DECK


# --- the round-2 mutant pass's survivors ------------------------------------------------------------------------ #
def test_migakus_replace_runs_in_the_language_it_was_asked_in(main, runs):
    """`start` takes the language the question was read for, never the window's current one."""
    m = importers.open_migaku(main)
    main.services.settings.set({"target_language": "zh"})
    assert wait_until(lambda: m.language == "zh")
    m.start(MIGAKU, "ja", "2,3,0,0")
    assert runs.calls[-1].argv[2:4] == ["--language", "ja"]


# --- round 8 row 45: every press reacts at once ------------------------------------------------------------------- #
def test_choose_paints_its_arc_before_the_export_is_read_and_a_press_meanwhile_reads_nothing(main, runs,
                                                                                            monkeypatch):
    # The file picked, *Choose…* said nothing until the export's words were read (a worker): its arc now turns from
    # the pick, painted before the read is handed over, and goes when the question opens.
    from tests.qt.press_handover import HandOver, arc_turning
    _known(CURRENT)
    monkeypatch.setattr(importers, "_pick_file", lambda *a: MIGAKU)
    w = importers.open_migaku(main)
    assert QTest.qWaitForWindowExposed(w)
    handed = HandOver(monkeypatch, w.choose, lambda: arc_turning(w.choose))
    w.choose.click()
    read = handed.at("migaku_plan")
    assert read.shown and read.painted >= 1 and w.choose.isEnabled()      # never greyed
    w.choose.click()
    assert [h.name for h in handed].count("migaku_plan") == 1
    assert wait_until(lambda: _card(w) is not None) and not arc_turning(w.choose)


def test_a_second_choose_while_the_first_file_is_read_opens_no_dialog(main, runs, monkeypatch):
    # P5-A1: *Choose…* stays enabled while the file picked is read, so a second press opened the file dialog again —
    # its file was dropped, and the question that came was the FIRST file's. A press while one is live: no dialog.
    import threading
    from app import importers_view
    _known(CURRENT)
    gate, real = threading.Event(), importers_view.migaku_plan

    def held(path, language):
        gate.wait(5)
        return real(path, language)
    monkeypatch.setattr(importers_view, "migaku_plan", held)
    picks = []
    monkeypatch.setattr(importers, "_pick_file", lambda *a: picks.append(1) or MIGAKU)
    w = importers.open_migaku(main)
    assert QTest.qWaitForWindowExposed(w)
    w.choose.click()
    w.choose.click()                                      # the first file still being read
    assert len(picks) == 1
    gate.set()
    assert wait_until(lambda: _card(w) is not None)



# --- Kantan-B4 (Mattias, #testers 2026-11-12): a removed title added again is offered back, never only "taken" ----- #
def _removed_epub(tmp_path, name="消滅世界"):
    """A real store with the book extracted into Current and then removed whole (its files to the trash) -> (the
    EPUB's path, the trash ids)."""
    from tests.test_extract import _epub, _removed_book, _store_library
    _store_library("ja")
    src, trash_ids, _old = _removed_book(tmp_path, "ja", name)
    return src, trash_ids


def _library_is(main, monkeypatch, language):
    """The main window's writer's library, as Put back reads it (`give_back` is the test's own)."""
    monkeypatch.setattr(importers.ExtractWindow, "_writing_library", lambda _self: language)


def _offered(w, src):
    w.path.setText(src)
    w.choose(src)
    w.go.click()
    assert wait_until(lambda: w.back_door.isVisibleTo(w), 10)


def test_B4_a_removed_titles_name_offers_put_back_and_add_as_new_never_only_taken(main, runs, tmp_path):
    src, _ids = _removed_epub(tmp_path)
    w = importers.open_extract(main)
    _offered(w, src)
    assert w.status.text() == strings.EXTRACT_IN_REMOVED.format(title="消滅世界", left="30 days left")
    assert w.new_door.isVisibleTo(w) and w.name.text() == "消滅世界"        # his name kept, never "消滅世界 2"
    assert "消滅世界 2" in w.new_door.toolTip() and "消滅世界" in w.back_door.toolTip()
    assert runs.calls == [] and not w.busy()
    assert problems(w)[0] == []                                    # the doors wired, tipped and named


def test_B4_put_back_is_the_removed_lists_own_command_with_this_titles_trash_ids(main, runs, tmp_path, monkeypatch):
    from app.qt import removed
    src, trash_ids = _removed_epub(tmp_path)
    given = []

    def give_back(shell, ids, text, told=None):
        given.append((list(ids), text))
        told("saved")
        return 1
    monkeypatch.setattr(removed, "give_back", give_back)
    _library_is(main, monkeypatch, "ja")
    w = importers.open_extract(main)
    _offered(w, src)
    said = []
    monkeypatch.setattr(removed, "give_back", lambda *a, **k: (said.append(w.status.text()), give_back(*a, **k))[1])
    w.back_door.click()
    assert said == [strings.EXTRACT_PUTTING_BACK.format(title="消滅世界")]     # the press's answer, before the write
    assert given == [(sorted(trash_ids), strings.REMOVED_BACK.format(title="消滅世界"))]
    assert w.status.text() == strings.EXTRACT_PUT_BACK_DONE.format(title="消滅世界")
    assert not w.back_door.isVisibleTo(w) and not w.new_door.isVisibleTo(w) and runs.calls == []


def test_B4_put_back_in_another_language_writes_nothing_and_says_where_removed_is(main, runs, tmp_path, monkeypatch):
    """The window's library is Chinese now: these trash ids are the Japanese store's — never given to that writer."""
    from app.qt import removed
    src, _ids = _removed_epub(tmp_path)
    monkeypatch.setattr(removed, "give_back", lambda *a, **k: pytest.fail("given to another library's writer"))
    _library_is(main, monkeypatch, "zh")
    w = importers.open_extract(main)
    _offered(w, src)
    w.back_door.click()
    assert w.status.text() == strings.EXTRACT_PUT_BACK_FAILED.format(title="消滅世界")


def test_B4_add_as_new_starts_extract_with_as_new_under_his_name(main, runs, tmp_path):
    src, _ids = _removed_epub(tmp_path)
    w = importers.open_extract(main)
    _offered(w, src)
    w.new_door.click()
    [call] = runs.calls
    assert call.argv[:5] == ["extract.py", "--language", "ja", f"--file={src}", "--name=消滅世界"]
    assert call.argv[-1] == "--as-new"
    runs.end(0, extract.result_line(extract.Result(0, 4, "消滅世界", "now", True, None, None, "消滅世界 2")))
    assert w.status.text() == strings.EXTRACT_DONE.format(parts=4, section="Current", name="消滅世界") + \
        strings.EXTRACT_FREED.format(freed="消滅世界 2")


def test_B4_the_same_book_under_a_new_name_is_offered_back_and_add_as_new_frees_nothing(main, runs, tmp_path):
    src, _ids = _removed_epub(tmp_path)
    w = importers.open_extract(main)
    w.name.setText("消滅世界 新版")
    _offered(w, src)
    assert w.new_door.isVisibleTo(w)
    w.new_door.click()
    [call] = runs.calls
    assert "--name=消滅世界 新版" in call.argv and "--as-new" not in call.argv


def test_B4_another_name_or_file_takes_the_offer_away(main, runs, tmp_path):
    src, _ids = _removed_epub(tmp_path)
    w = importers.open_extract(main)
    _offered(w, src)
    w.name.setText("別の名前")
    assert not w.back_door.isVisibleTo(w) and not w.new_door.isVisibleTo(w)
    w.new_door.click()                                             # (hidden: nothing to add as new)
    assert runs.calls == []
    _offered(w, src)
    w.choose(_text(tmp_path))
    assert not w.back_door.isVisibleTo(w)



def test_B4_r1_a_language_switch_takes_the_offer_away(main, runs, tmp_path):
    """r1 #5: the offer was the other library's — a switch drops it, so Add as new never writes there."""
    src, _ids = _removed_epub(tmp_path)
    w = importers.open_extract(main)
    _offered(w, src)
    w.language_changed("zh")
    assert w.offer is None and not w.new_door.isVisibleTo(w) and not w.back_door.isVisibleTo(w)
    w._add_new()
    assert runs.calls == []


def test_B4_r1_add_as_new_takes_the_options_as_they_are_at_the_press(main, runs, tmp_path):
    src, _ids = _removed_epub(tmp_path)
    w = importers.open_extract(main)
    _offered(w, src)
    w.section.setCurrentIndex(2)
    w.value.setText("0")
    w.new_door.click()
    assert w.status.text() == strings.EXTRACT_FAULTS["length"] and runs.calls == []
    w.value.setText("800")
    _offered(w, src)
    w.value.setText("400")                                         # changed after the offer: the press's own
    w.new_door.click()
    [call] = runs.calls
    assert "goal" in call.argv and "--value=400" in call.argv and call.argv[-1] == "--as-new"


def test_B4_r1_a_name_that_couldnt_be_freed_says_so_never_taken(main, runs, tmp_path):
    src, _ids = _removed_epub(tmp_path)
    w = importers.open_extract(main)
    _offered(w, src)
    w.new_door.click()
    runs.end(2, extract.result_line(extract.Result(2, 0, "消滅世界", "now", False, "busy")))
    assert w.status.text() == strings.EXTRACT_FREE_BUSY.format(name="消滅世界")


def test_B4_r1_a_purged_removed_title_offers_add_as_new_alone(main, runs, tmp_path):
    """r1 #3: its files left the trash (past 30 days): no Put back to offer, but Add as new takes the name."""
    from app import library_store as ls
    src, trash_ids = _removed_epub(tmp_path)
    data_dir = get_data_path("ja")
    store = ls.open_store("ja", data_dir, get_user_files_path("ja"))
    try:
        for r in store.trash_rows(trash_ids):
            os.remove(os.path.join(data_dir, *r["trashed_path"].split("/")))
    finally:
        store.close()
    w = importers.open_extract(main)
    w.path.setText(src)
    w.choose(src)
    w.go.click()
    assert wait_until(lambda: w.new_door.isVisibleTo(w), 10)
    assert not w.back_door.isVisibleTo(w)
    assert w.status.text() == strings.EXTRACT_REMOVED_GONE.format(name="消滅世界")



def test_B4_r2_add_as_new_follows_extracts_own_gate(main, runs, tmp_path, monkeypatch):
    """r2 S-2: what greys Extract greys Add as new (here: busy with another child)."""
    src, _ids = _removed_epub(tmp_path)
    w = importers.open_extract(main)
    _offered(w, src)
    w.begin_write()
    w.refresh()
    assert not w.go.isEnabled() and not w.new_door.isEnabled()
    w._add_new()
    assert runs.calls == []
    w.end_write()
    w.refresh()
    assert w.new_door.isEnabled()


def test_B4_r2_another_file_typed_since_the_offer_is_checked_again(main, runs, tmp_path):
    """r2 N-2: the path field edited without leaving it: Add as new asks the check again, never extracts it on the
    first file's answer."""
    src, _ids = _removed_epub(tmp_path)
    w = importers.open_extract(main)
    _offered(w, src)
    w.path.setText(_text(tmp_path))                     # (no editingFinished: the field kept the focus)
    w.new_door.click()
    assert runs.calls == [] or "--as-new" not in runs.calls[-1].argv


def test_B4_r2_the_trash_moving_elsewhere_takes_the_offer_away(main, runs, tmp_path):
    """r2 N-3: put back from the Removed list (or a Remove's Undo) while the offer shows: it goes, with its line."""
    from app.qt import removed
    src, _ids = _removed_epub(tmp_path)
    w = importers.open_extract(main)
    _offered(w, src)
    removed.trash_heard(main, SimpleNamespace(trash_ids=[1], restored=[]))
    assert w.offer is None and not w.back_door.isVisibleTo(w) and w.status.text() == ""
