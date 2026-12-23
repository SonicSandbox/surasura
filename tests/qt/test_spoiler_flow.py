"""*Spoilers* as a learner walks it (SPOILER-SAFE; the three step names Sonic's, the other words PROVISIONAL): the real
window and its settings service writing settings.json, the presses a person makes, Connect's look and Swap's record in
between, then the Generate that reads what was written.

The learner opens Settings › Sentences, presses *None*: settings.json says so and *Card sentences* greys out with its
line. Connect's next look works out the switch-on offer from its own record (cards it made from an episode not
watched, never studied in Anki); *Needs you* shows it, and *Swap them* asks the one Swap for each card, off the
window's thread, then the card goes. On Current, ⋯ now offers *Seen it before*, its press sets the title's mark with
its toast. Back at *Allowed*: the dial is lit again, ⋯ has no entry, the offer is forgotten. Then a level-2 Generate
of a real library under *None* gives no word a line from anything unwatched, and once an episode is marked watched,
the next Generate takes the words' lines from it (the journey's line moves to it).
What a wrong answer would cost: a press that never reaches settings.json, a dial left live that *None* silences, an
offer that never shows or whose *Swap them* asks nothing (or freezes the window), a ⋯ entry that sets nothing, or a
list that still shows a line from an episode you haven't watched — the spoiler the setting promises to keep away.
"""
import csv
import json
import os
import subprocess
import sys
import threading

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from app import anki_connect, path_utils
from app.qt import settings_strings as S
from app.qt import strings
from app.services import needs as service
from tests import plan_file_cases as cases
from tests.fixtures import window_seed
from tests.qt.conftest import wait_until
from tests.qt.test_drag import open_window
from tests.qt.test_item_menu import calls, names, rows_of, split_parts
from tests.qt.test_needs_you import NeedsWriter, _stones_sheet, button, entry_of, settle  # noqa: F401 (the sheet)
from tests.qt.test_settings_pass_flow import open_settings, saved

FEST = ("文化祭", "ぶんかさい")            # a word Connect made a card for from an episode not watched (ja)
OTHER = ("準備", "じゅんび")


class FlowWriter(NeedsWriter):
    """*Needs you*'s commands and ⋯ *Seen it before*, recorded."""

    def set_seen_before(self, work_ids, on, label=None):
        return self._put("set_seen_before", [], label, work_ids=list(work_ids), on=on)


@pytest.fixture
def flow(qapp):
    made = []

    def make(connect):
        data = path_utils.get_data_path("ja")
        os.makedirs(data, exist_ok=True)
        seed = window_seed.build()
        writer = FlowWriter(seed.library)
        win, services = open_window(qapp, seed, writer)
        made.append((win, services))
        ny = win.needs_you
        ny.data_dir = data
        ny.read_settings = lambda: {"connect_enabled": True, "connect_video_folders": {}}
        ny.read_connect = lambda _lang: connect
        ny.read_asks = lambda: []
        settle(ny)
        return win, writer, ny
    yield make
    for win, services in made:
        win.close()
        services.shutdown(0.5)


def _centre(choice, value):
    """Where a person points at `choice`'s option `value`: its tile's middle (S7's tiles)."""
    return choice.tiles[choice.values().index(value)].geometry().center()


def _press(choice, value):
    """A mouse press on `choice`'s option `value`, where a person clicks it."""
    QTest.mouseClick(choice, Qt.MouseButton.LeftButton, pos=_centre(choice, value))


def _hover(choice, value):
    """The pointer over `choice`'s option `value` (a move, as a person's): the bubble says that option's own tip."""
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QApplication
    pos = QPointF(_centre(choice, value))
    QApplication.sendEvent(choice, QMouseEvent(QEvent.Type.MouseMove, pos, QPointF(choice.mapToGlobal(pos)),
                                               Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                               Qt.KeyboardModifier.NoModifier))
    return choice.toolTip()


def _spoilers_saved():
    return ((saved() or {}).get("logic") or {}).get("spoilers")


def _made(ledger, item_id, cards):
    """Connect made `cards` [(note, (word, reading), sentence)] from `item_id`'s lines (a finished first mining)."""
    job_id = ledger.queue("ja", item_id, "line", None)
    ledger.set_state(job_id, "done")
    for note, (word, reading), sentence in cards:
        ledger.conn.execute("INSERT INTO outcomes (job_id, word, reading, sentence, outcome, note_id, attempt) "
                            "VALUES (?, ?, ?, ?, 'made', ?, 1)", (job_id, word, reading, sentence, note))
    ledger.conn.commit()


def test_a_learner_turns_spoilers_to_none_swaps_the_offer_marks_a_title_seen_and_turns_it_back(flow, monkeypatch):
    from app.connect import kick, ledger as book, sentences, spoiler_offer, swap
    main = threading.main_thread()
    # Anki: notes 101 and 102 never studied, 103 studied; the episode they came from (item 2) not watched, item 1 is
    monkeypatch.setattr(anki_connect, "find_cards", lambda _url, query: [
        int(n) * 10 for n in query.split(":", 1)[1].split(",")])
    monkeypatch.setattr(anki_connect, "cards_info", lambda _url, ids, chunk=250: [
        {"cardId": c, "note": c // 10, "reps": 4 if c // 10 == 103 else 0} for c in ids])
    monkeypatch.setattr(sentences, "spoiler_items", lambda *_a: frozenset([1]))
    monkeypatch.setattr(swap, "choose_line", lambda _lang, word, avoid=(), reading=None, **_k:
                        (1, "watched line") if word == FEST[0] else None)
    swap_threads = []
    real_make = swap.make_card
    monkeypatch.setattr(swap, "make_card", lambda *a, **k: (
        swap_threads.append(threading.current_thread() is not main), real_make(*a, **k))[1])
    monkeypatch.setattr(swap, "word_state", lambda *_a, **_k: None)       # the word not known, not ignored
    with book.Ledger() as ledger:
        _made(ledger, 1, [(100, OTHER, "a watched episode's line")])
        _made(ledger, 2, [(101, FEST, "an unwatched line"), (102, OTHER, "another unwatched line")])
        _made(ledger, 3, [(103, FEST, "studied already")])
    connect = {"jobs": [], "gaps": [], "needs": []}
    win, writer, ny = flow(connect)

    # Settings › Sentences: *Spoilers* is a main row at *Allowed*; *Card sentences* lit
    page = open_settings(win)
    view = page.rows["spoilers"]
    assert wait_until(lambda: view.isVisibleTo(page), 5), "a main row, never under More options"
    choice = view.controls[0]
    dial = page.rows["connect_sentence_dial"]
    assert choice.value() == "allowed" and all(c.isEnabled() for c in dial.controls)
    a, _b = split_parts(win)
    assert "seen" not in names(win.items.entries(rows_of(win)[a])), "Allowed: ⋯ has no *Seen it before*"

    _press(choice, "none")
    assert wait_until(lambda: _spoilers_saved() == "none", 10), "the press reaches settings.json"
    assert wait_until(lambda: not any(c.isEnabled() for c in dial.controls), 5), "None silences *Card sentences*"
    assert dial.help.text() == S.QUIET["spoilers"]
    # Sonic (12-09): *None*'s own hover says what ⏳ means and names *Keep studying watched episodes* for a card right
    # after watching; the other steps keep the row's ?
    tip = _hover(choice, "none")
    assert tip == S.OPTION_TIPS["spoilers"]["none"] and tip.startswith("⏳")
    assert S.ROWS["keep_watched"][0] in tip and len(tip.split()) <= 25
    assert _hover(choice, "allowed") == S.ROWS["spoilers"][2]

    # Connect's next look works the offer out from what was written; *Needs you* reads it
    with book.Ledger() as ledger:
        spoiler_offer.check(ledger, "ja", saved(), "http://127.0.0.1:8765")
    connect["spoiler_offer"] = service.spoiler_offer("ja")
    assert connect["spoiler_offer"]["cards"] == 1 and connect["spoiler_offer"]["none"] == 1, \
        "101 can take a watched line; 102 has none yet; 103 was studied; 100 is from a watched episode"
    settle(ny)
    entry = entry_of(ny, service.SPOILER_OFFER)
    assert entry.title == "2 cards waiting in Anki have a sentence from something you haven't watched"
    stamp = kick.wake_stamp()
    button(ny, entry.key, "swap_spoilers").click()
    assert wait_until(lambda: swap_threads and spoiler_offer.offer("ja") is None, 10)
    assert swap_threads == [True], "one Swap ask, off the window's thread"
    with book.Ledger() as ledger:
        asks = ledger.conn.execute("SELECT word, old_note, old_card, by, state FROM swaps WHERE language = 'ja'"
                                   ).fetchall()
    assert asks == [(FEST[0], 101, 1010, swap.BY_SWAP, swap.ASKED)], "the full Swap, the old card named"
    assert kick.wake_stamp() != stamp, "Connect woken to make it"
    connect["spoiler_offer"] = service.spoiler_offer("ja")
    settle(ny)
    assert not [e for e in ny.entries if e.kind == service.SPOILER_OFFER], "answered: the card goes"

    # Current › ⋯: *Seen it before* now, its press sets the title's mark with its toast
    win.show_tab("current")
    row = rows_of(win)[a]
    assert "seen" in names(win.items.entries(row))
    win.items.menu_pick(row, "seen")
    assert calls(writer, "set_seen_before") == [("set_seen_before", [], {"work_ids": [row.work_id], "on": True})]
    assert wait_until(lambda: win.toasts.card.message == strings.ITEM_SEEN_ON.format(title=row.title), 5)

    # back at *Allowed*: the dial lit, ⋯ without the entry, the offer forgotten
    win.show_tab("settings")
    _press(choice, "allowed")
    assert wait_until(lambda: _spoilers_saved() in ("allowed", None), 10)
    assert wait_until(lambda: all(c.isEnabled() for c in dial.controls), 5)
    assert "seen" not in names(win.items.entries(rows_of(win)[a]))
    with book.Ledger() as ledger:
        spoiler_offer.check(ledger, "ja", saved(), "u")
        assert ledger.conn.execute("SELECT COUNT(*) FROM meta WHERE key = 'spoiler_offer:ja'").fetchone()[0] == 0


# --- the Generate half: the list a level-2 Generate writes under *None*, before and after a watched mark ------------ #

FIRST = {"ja": "HighPriority/gotoubun_ep01.srt", "zh": "HighPriority/zh_high_1.txt"}

_WATCH = r'''
import sys
from app import library_store
from app.path_utils import get_data_path, get_user_files_path
s = library_store.open_store(sys.argv[1], get_data_path(sys.argv[1]), get_user_files_path(sys.argv[1]))
item = s.conn.execute("SELECT id FROM items WHERE rel_path = ?", (sys.argv[2],)).fetchone()[0]
s.set_watched([item])
print(s.conn.execute("SELECT watched FROM items WHERE id = ?", (item,)).fetchone()[0])
s.close()
'''


def _lines(root):
    """{(word, reading): [the files of its lines, in order]} in the list a Generate wrote (Src 1… the journey's)."""
    with open(os.path.join(root, "results", "priority_learning_list.csv"), encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    n = sum(1 for c in rows[0] if c.startswith("Src "))
    return {(r["Word"], r["Reading"]): [r[f"Src {i}"] for i in range(1, n + 1) if r[f"Src {i}"]] for r in rows}


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_under_none_the_list_takes_no_unwatched_line_and_a_watched_mark_lets_its_episode_in(tmp_path, language):
    """rp2 Generated with *None* and nothing watched: no word has a line (nothing is safe; the journey says *no
    sentence yet*). The first episode marked watched through the store, the next Generate gives words met there a
    line, every one of them from that episode — never from one still unwatched."""
    root = str(tmp_path)
    case = f"rp2-{language}"
    cases.build(root, case)
    with open(os.path.join(root, "settings.json"), "w", encoding="utf-8") as f:
        json.dump({"logic": {"spoilers": "none"}}, f)
    cases.generate(root, case)
    before = _lines(root)
    assert before and not any(before.values()), "nothing watched: no word has a line"
    p = subprocess.run([sys.executable, "-c", _WATCH, language, FIRST[language]], cwd=cases.REPO,
                       env=cases.child_env(root), capture_output=True, text=True, encoding="utf-8")
    assert p.stdout.strip() == "1", p.stderr[-1500:]
    cases.generate(root, case)
    after = _lines(root)
    lit = {w: files for w, files in after.items() if files}
    assert lit, "the watched episode's words now have its lines"
    assert {f for files in lit.values() for f in files} == {FIRST[language]}, "only the watched episode's lines"
