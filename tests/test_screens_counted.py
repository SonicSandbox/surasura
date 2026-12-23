"""Every page, section and window has its counts (COUNT-PAGES, 2026-12-22): what one open, one press and one scroll
notch cost it in paints, layout passes and reads (`tests/qt/work_counts.py`, rules R0 to R6). Redraw waste reached the
learner by feel on the screens nobody had counted; a new one with no count fails here instead.

The guard reads the source (`tests/screen_sites.py`, AST, never imported): each screen it finds has, for each of the
three moves, a test decorated `@work_counts.counts("<screen>", …)` in a `test_wc_*.py` file, or its row in
`tests/screens_pending.py`, which is frozen: rows leave it, none is added.
"""
import re

import pytest

from tests import screen_sites
from tests.screen_sites import moves_of
from tests.screens_pending import NEVER, OLD_TK, PENDING

HOW = ('add its test in tests/qt/test_wc_<name>.py: @work_counts.counts("{screen}", {moves}) over a '
       'work_counts.measure(…) (still="why" when nothing in it scrolls); tests/screens_pending.py is frozen')


def problems(found, counted, wrong=(), pending=PENDING, old=(*OLD_TK, *NEVER)):
    """What the tree breaks, in plain words (empty: every screen has its counts, or its row)."""
    out = list(wrong)
    for screen in sorted(found - set(old)):
        missing = [m for m in moves_of(screen) if m not in counted.get(screen, ())]
        listed = pending.get(screen, "").split()
        bare = [m for m in missing if m not in listed]
        if bare:
            out.append(f"{screen}: nothing counts its {', '.join(bare)}: "
                       + HOW.format(screen=screen, moves=", ".join(f'"{m}"' for m in bare)))
        done = [m for m in listed if m not in missing]
        if done:
            out.append(f"tests/screens_pending.py lists {screen}'s {', '.join(done)}, which a test counts now (or is "
                       f"no move): take it off the row")
    out += [f"tests/screens_pending.py lists {s}, which the source no longer holds: remove the row"
            for s in sorted((set(pending) | set(old)) - found)]
    out += [f"a test counts {s}, which is no screen of the source (tests/screen_sites.py names them)"
            for s in sorted(set(counted) - found)]
    return out


def _tree(tmp_path, files):
    for rel, text in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return str(tmp_path)


# --- the guard, on the real tree ------------------------------------------------------------------------------------ #
def test_every_screen_the_app_can_open_has_its_counts_or_its_row():
    counted, wrong = screen_sites.counted()
    assert problems(screen_sites.screens(), counted, wrong) == []


# --- the guard, on planted trees ------------------------------------------------------------------------------------- #
SHELL = "\n".join([
    "from PyQt6.QtCore import Qt",
    "from PyQt6.QtWidgets import QMainWindow, QWidget",
    "from app.qt import motion, stats_parts as parts, windows",
    "from app.qt.nook import Nook",
    "class NewWindow(windows.SecondaryWindow): pass",                        # by its base
    "class Drawer(motion.Overlay): pass",
    "class Weeks(parts.Slab): pass",                                         # a section, under a name that says nothing
    "class Base(motion.Overlay): pass",                                      # (a base only: no screen)
    "class Card(Base): pass",
    "class Bare(QWidget):",                                                  # a window by its flag
    "    def __init__(self):",
    "        super().__init__(None, Qt.WindowType.Window)",
    "class LogPage(QWidget): pass",                                          # by its name
    "from app.qt.sheets import _Slip",                                       # (imported to be a base: no screen)
    "class Note(_Slip): pass",
    "class Row(QWidget): pass",                                              # (a part of a page: no screen)
    "class Shell(QMainWindow):",
    "    def __init__(self):",
    "        self.nook = Nook(self)",
    "    def lay_out(self):",
    "        self._pages.addWidget(self.nook)",                              # by the stack it goes into
    "        self.box.addWidget(Row(self))",
])
FOUND = {"app/qt/shell.py:NewWindow", "app/qt/shell.py:Drawer", "app/qt/shell.py:Weeks", "app/qt/shell.py:Card",
         "app/qt/shell.py:Bare", "app/qt/shell.py:LogPage", "app/qt/shell.py:Note", "app/qt/shell.py:Shell", "app/qt/nook.py:Nook"}
NOOK = "from PyQt6.QtWidgets import QWidget\nclass Nook(QWidget): pass\n"
SHEETS = "from app.qt import motion\n# PyQt6\nclass _Slip(motion.Overlay): pass\n"


def test_a_planted_page_is_found_however_it_is_made_and_fails_with_neither_a_count_nor_a_row(tmp_path):
    root = _tree(tmp_path, {"app/qt/shell.py": SHELL, "app/qt/nook.py": NOOK, "app/qt/sheets.py": SHEETS,
                            "templates/week/page.html": "<html>"})
    found = screen_sites.screens(root)
    assert found == FOUND | {"templates/week/page.html"}
    got = problems(found, {}, pending={}, old=())
    assert len(got) == len(found) and all("nothing counts its open, press, scroll" in p for p in got)


def test_a_count_covers_the_moves_it_names_and_a_row_the_rest(tmp_path):
    root = _tree(tmp_path, {
        "app/qt/nook.py": NOOK, "app/qt/shell.py": "from PyQt6.QtWidgets import QWidget\n"
        "from app.qt.nook import Nook\nclass Host(QWidget):\n    def f(self):\n        self.stack.addWidget(Nook())\n",
        "tests/qt/test_wc_nook.py": "from tests.qt import work_counts as wc\n"
        '@wc.counts("app/qt/nook.py:Nook", "open", still="one line")\ndef test_open(): pass\n'})
    found = screen_sites.screens(root)
    counted, wrong = screen_sites.counted(root)
    assert found == {"app/qt/nook.py:Nook"} and counted == {"app/qt/nook.py:Nook": {"open", "scroll"}} and not wrong
    got = problems(found, counted, pending={}, old=())
    assert len(got) == 1 and "nothing counts its press:" in got[0]
    assert problems(found, counted, pending={"app/qt/nook.py:Nook": "press"}, old=()) == []


def test_a_row_left_over_a_count_of_no_screen_and_a_move_misspelt_each_fail(tmp_path):
    root = _tree(tmp_path, {"modules/junban/tests/test_wc_x.py":
                            "from tests.qt.work_counts import counts\nNAME = 'x'\n"
                            '@counts("app/qt/gone.py:Gone", "open")\ndef test_a(): pass\n'
                            '@counts(NAME, "open")\ndef test_b(): pass\n@counts("x", "opens")\ndef test_c(): pass\n'})
    counted, wrong = screen_sites.counted(root)
    assert [w.split(":")[2] for w in wrong] == ["test_b", "test_c"]
    here = "app/qt/here.py:HerePage"
    got = problems({here}, {**counted, here: {"open"}}, pending={here: "open press scroll", "app/a.py:A": "open"},
                   old=("app/b.py:B",))
    assert len(got) == 4
    assert sum("which a test counts now" in p for p in got) == 1 and sum("no longer holds" in p for p in got) == 2
    assert sum("is no screen of the source" in p for p in got) == 1


def test_a_new_tk_window_a_chapter_and_a_tool_are_screens_too(tmp_path):
    root = _tree(tmp_path, {
        "app/old.py": "import tkinter as tk\nclass W:\n    def show(self):\n        self.top = tk.Toplevel(self.root)\n",
        "app/qt/settings_catalog.py": 'ACTS = (("words", ("know", "level")),)\n',
        "app/qt/settings_tools_strings.py": 'TOOLS = {"hato": ("hato", "", "")}\n'})
    assert screen_sites.screens(root) == {"app/old.py:W.show", "settings › know", "settings › level", "tools › hato"}


def test_a_list_the_scan_reads_that_moved_fails_by_name_never_reads_as_no_chapters(tmp_path):
    root = _tree(tmp_path, {"app/qt/settings_catalog.py": "CHAPTERS = ()\n"})
    with pytest.raises(LookupError, match=re.escape("app/qt/settings_catalog.py gives no ACTS")):
        screen_sites.screens(root)
