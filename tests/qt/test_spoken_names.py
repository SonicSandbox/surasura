"""NEEDS-TRUE: what a screen reader is told never keeps a blank. A name is words from `strings` with the figure filled
in (*How much of N3 do you know?*); given as the template, the reader says *How much of level do you know?*.

Two looks: every page of the main window as built (each widget's name and description, shown or not), and the source
itself — a template handed over as a name in a window no test opens."""
import ast
import importlib
import re
from pathlib import Path

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication, QWidget

from app.qt import shell, stats_page
from tests.qt.test_settings_live import fakes, make    # noqa: F401  (the fixture)
from tests.qt.test_settings_page import ALL_ON
from tests.qt.test_stats_page import FIGURES, FIGURES_ZH, _answer, _show, main, no_bank    # noqa: F401  (fixtures)

BLANK = re.compile(r"\{[a-z_]*\}")
QT = Path(shell.__file__).parent


def blanks(top):
    """[(the widget's class, its name or description)] of `top` and everything in it that keeps a `{word}`."""
    return sorted({(type(w).__name__, words) for w in [top, *top.findChildren(QWidget)]
                   for words in (w.accessibleName(), w.accessibleDescription()) if BLANK.search(words)})


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_no_page_of_the_window_names_anything_with_a_blank_left_in_it(main, monkeypatch, language):    # noqa: F811
    _answer(monkeypatch, of={"ja": FIGURES, "zh": FIGURES_ZH})
    page = _show(main)
    page.set_language(language)
    assert blanks(main) == [], "Stats as its board"
    for key in stats_page.SECTIONS:
        page.open_section(key)
        QApplication.processEvents()
        assert blanks(page) == [], key
    for tab in shell.TABS:
        main.show_tab(tab)
        QApplication.processEvents()
        assert blanks(main) == [], tab


@pytest.mark.parametrize("view", ["words", "grammar"])
def test_the_jlpt_slabs_spoken_name_is_the_question_it_shows(main, monkeypatch, view):    # noqa: F811
    _answer(monkeypatch)
    slab = _show(main).sections["jlpt"]
    assert slab.accessibleName() == slab.question.text()
    slab.set_view(view)
    assert slab.accessibleName() == slab.question.text() and not BLANK.search(slab.accessibleName())


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_no_row_of_settings_or_tools_names_anything_with_a_blank_left_in_it(qapp, fakes, language):    # noqa: F811
    # every row there is, both sides, each with its live line (the last update check's mark is one, hidden till it fails)
    page, _store, _shell = make(fakes, dict(ALL_ON), language=language)
    assert blanks(page) == []


# --- the source ----------------------------------------------------------------------------------------------------- #
def _named(tree):
    """Every expression handed over as a spoken name: `setAccessibleName(x)`, `setAccessibleDescription(x)`,
    `name=x`."""
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        if isinstance(call.func, ast.Attribute) and call.func.attr in ("setAccessibleName", "setAccessibleDescription"):
            yield from call.args[:1]
        yield from (k.value for k in call.keywords if k.arg == "name")


def _constant(node, spaces):
    """The words a `strings.X`, `strings.X[…]` of the app's own word files stands for ([] for anything else)."""
    path = []
    while isinstance(node, (ast.Subscript, ast.Attribute)):
        if isinstance(node, ast.Attribute):
            path.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name) or node.id not in spaces or len(path) != 1:
        return []
    out, todo = [], [getattr(spaces[node.id], path[0], None)]
    while todo:
        value = todo.pop()
        if isinstance(value, str):
            out.append(value)
        elif isinstance(value, dict):
            todo += value.values()
        elif isinstance(value, (list, tuple)):
            todo += value
    return out


def _spaces(tree):
    """{the name a file knows a word file by: that module}"""
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "app.qt":
            out.update({(a.asname or a.name): importlib.import_module(f"app.qt.{a.name}")
                        for a in node.names if a.name.endswith("strings")})
    return out


def test_no_file_hands_over_a_template_as_a_spoken_name():
    wrong, seen = [], 0
    for path in sorted(QT.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        spaces = _spaces(tree)
        for node in _named(tree):
            words = _constant(node, spaces)
            seen += bool(words)
            wrong += [f"{path.name}:{node.lineno} {w}" for w in words if BLANK.search(w)]
    assert seen > 60, "it finds the names there are"
    assert wrong == []
