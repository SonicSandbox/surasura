"""Every page, section and window the app can open, found in the source (AST, never imported), and the count tests that
name them (COUNT-PAGES, 2026-12-22): the scan behind `tests/test_screens_counted.py`. Why: the counts of
`tests/qt/work_counts.py` (what one open, one press and one scroll notch cost) stood on the screens someone had thought
of; nothing asked them of a new one.

A **screen** is named `<file>:<class>`, or by what the source lists where one class draws many:
- a widget class of the window (`app/qt/`, the public modules) that is
  - a window or an overlay by its base (`ROOTS`: `windows.SecondaryWindow`, `motion.Overlay`, a `QMainWindow`, a
    `QDialog`, …), a page (`screens.Page`, the wizard's `_Page`) or a section (`stats_parts.Slab`, `settings_page.Slab`);
  - made a window by its own `super().__init__(…, Qt.WindowType.Window / Dialog)`;
  - put into a stack of pages (`….pages.addWidget(x)`, `….stack.addWidget(x)`);
  - or named as one (`WORDS`: `…Page`, `…Window`, `…Screen`, `…Section`, `…Sheet`, `…Wizard`, `…Dialog`; a name led by `_` is its file's own part).
  A base only (another screen's class, never made itself) is no screen: its subclasses are.
- `settings › <chapter>`: each chapter of `settings_catalog.ACTS`; `tools › <tool>`: each panel of
  `settings_tools_strings.TOOLS`;
- each page under `templates/` (`templates/journey/page.html`);
- a Tk window (`tk.Toplevel` / `tk.Tk`, 2.x's: `app_entry.py dashboard`), by the class or function that makes it.

**Its counts** are the tests decorated `@work_counts.counts("<screen>", "open", "press", "scroll")` in a `test_wc_*.py`
file (the window's or a public module's), read here from the source. Private modules are left out (GitHub has none of
them): their own suites can run the same scan.
"""
import ast
import os
import re

from tests.flake_lints import _parse, _statements, _text
from tests.tier_sites import _aliases, _dotted

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULES = ("junban", "ukai", "youtube_downloader")            # the public ones
MOVES = ("open", "press", "scroll")


def moves_of(screen):
    """The moves a screen's counts cover: a chapter opens and scrolls with its page, a tool's panel scrolls with it."""
    return ("press",) if screen.startswith("settings › ") else MOVES[:2] if screen.startswith("tools › ") else MOVES



ROOTS = {"app.qt.windows.SecondaryWindow", "app.qt.motion.Overlay", "app.qt.screens.Page", "app.qt.wizard._Page",
         "app.qt.stats_parts.Slab", "app.qt.settings_page.Slab"}
QT_WINDOWS = {"QMainWindow", "QDialog", "QWizard", "QDockWidget", "QMessageBox"}
WIDGETS = re.compile(r"^PyQt6\.QtWidgets\.Q\w+$")
WORDS = re.compile(r"(Page|Window|Screen|Section|Sheet|Wizard|Dialog)$")
_STACKS = re.compile(r"\b_?(pages|stack)\.(add|insert)Widget\(")     # `<…>.pages.addWidget(x)`: x is a page
TK = {"tkinter.Toplevel", "tkinter.Tk"}
_TK = re.compile(r"\b(Toplevel|Tk)\b")


def _walk(root, top, suffix):
    out = []
    for folder, dirs, names in os.walk(os.path.join(root, top)):
        dirs[:] = sorted(d for d in dirs if d not in ("tests", "__pycache__"))
        out += [os.path.relpath(os.path.join(folder, n), root).replace(os.sep, "/")
                for n in sorted(names) if n.endswith(suffix)]
    return out


def code_files(root=ROOT):
    """The app's and the public modules' .py files."""
    return _walk(root, "app", ".py") + [f for m in MODULES for f in _walk(root, f"modules/{m}", ".py")]


def _module(rel):
    return rel[:-3].replace("/", ".")


def _qualified(node, aliases, module, local):
    """The dotted name of a class, resolved through the imports; a bare local class is its module's."""
    dotted = _dotted(node, aliases)
    if dotted in local:
        return f"{module}.{dotted}"
    return dotted or ""


def _stacked(root, rel, tree, name_of):
    """The classes whose object goes into a stack of pages: given to it made on the spot, or under the name the same
    function (an attribute: the file) gave it."""
    lines = [_text(root, rel).count("\n", 0, m.start()) + 1 for m in _STACKS.finditer(_text(root, rel))]
    functions = [n for n in _statements(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and any(n.lineno <= line <= n.end_lineno for line in lines)]
    everywhere = {ast.unparse(t): n.value for n in _statements(tree) if isinstance(n, ast.Assign)
                  and isinstance(n.value, ast.Call) for t in n.targets if isinstance(t, ast.Attribute)} if functions else {}
    for f in functions:
        calls = [n for n in ast.walk(f) if isinstance(n, ast.Call)]
        given = everywhere | {ast.unparse(t): n.value for n in ast.walk(f) if isinstance(n, ast.Assign) for t in n.targets}
        for call in (c for c in calls if c.lineno in lines and _STACKS.search(ast.unparse(c.func) + "(")):
            for arg in call.args:
                made = arg if isinstance(arg, ast.Call) else given.get(ast.unparse(arg))
                if isinstance(made, ast.Call):
                    yield name_of(made.func)


def _qt(root):
    """{dotted class: (rel, name, bases, its own window flag)} of the widget code, and {the classes stacked as pages}."""
    classes, stacked = {}, set()
    for rel in code_files(root):
        if "PyQt6" not in _text(root, rel):
            continue
        tree, module = _parse(root, rel), _module(rel)
        aliases = _aliases(tree)
        own = {n.name: n for n in _statements(tree) if isinstance(n, ast.ClassDef)}
        for name, node in own.items():
            classes[f"{module}.{name}"] = (rel, name, [_qualified(b, aliases, module, own) for b in node.bases],
                                           _is_window(node))
        stacked |= set(_stacked(root, rel, tree, lambda f: _qualified(f, aliases, module, own)))
    return classes, stacked


def _made(root, rel, name):
    """Whether a file makes a `name` of `rel`'s itself (`Name(…)`), apart from the classes that take it for a base (a
    file that only imports it for that makes none)."""
    module = os.path.basename(rel)[:-3]
    own = re.compile(rf"(?<![\w.]){name}\(")
    other = re.compile(rf"\b{module}\.{name}\(")
    imported = re.compile(rf"from app\.qt\.{module} import [^\n]*\b{name}\b")
    return any((own if f == rel or imported.search(_text(root, f)) else other).search(line)
               and not line.lstrip().startswith("class ")
               for f in code_files(root) if name in _text(root, f) for line in _text(root, f).splitlines() if name in line)


def _is_window(node):
    """Whether the class's `super().__init__` asks a window or a dialog of Qt."""
    init = next((n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == "__init__"), None)
    for call in (n for n in ast.walk(init) if isinstance(n, ast.Call)) if init else ():
        f = call.func
        if isinstance(f, ast.Attribute) and f.attr == "__init__":
            flags = {n.attr for a in [*call.args, *(k.value for k in call.keywords)] for n in ast.walk(a)
                     if isinstance(n, ast.Attribute) and ast.unparse(n.value).endswith("WindowType")}
            if flags & {"Window", "Dialog"}:
                return True
    return False


def _chain(classes, name, seen=()):
    """Every dotted base of `name`, through the app's own classes."""
    for base in classes.get(name, (None, None, (), None))[2]:
        if base not in seen:
            yield base
            yield from _chain(classes, base, (*seen, base))


def _qt_screens(root):
    classes, stacked = _qt(root)
    found, bases = set(), set()
    for dotted, (rel, name, _b, window) in classes.items():
        above = set(_chain(classes, dotted))
        widget = any(WIDGETS.match(b) for b in above)
        if above & ROOTS or any(b.rsplit(".", 1)[-1] in QT_WINDOWS for b in above) \
                or widget and (window or dotted in stacked or WORDS.search(name) and name[0] != "_"):
            found.add(dotted)
            bases |= above
    return {f"{classes[d][0]}:{classes[d][1]}" for d in found if d not in ROOTS and (d not in bases or _made(root, *classes[d][:2]))}


def _literal(root, rel, name):
    """The value a module gives `name` at its top (a literal), or None without the file."""
    if not os.path.isfile(os.path.join(root, rel)):
        return None
    for node in _parse(root, rel).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise LookupError(f"{rel} gives no {name} at its top: tests/screen_sites.py reads the screens from it")


def _tk_screens(root):
    found = set()
    for rel in code_files(root):
        text = _text(root, rel)
        if "tkinter" not in text or not _TK.search(text):
            continue
        tree = _parse(root, rel)
        aliases = _aliases(tree)
        lines = [text.count("\n", 0, m.start()) + 1 for m in _TK.finditer(text)]

        def visit(node, owner, rel=rel, aliases=aliases, lines=lines):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.stmt) and not any(child.lineno <= n <= child.end_lineno for n in lines):
                    continue
                name = owner
                if isinstance(child, (ast.ClassDef, ast.FunctionDef)):
                    name = f"{owner}.{child.name}" if owner else child.name
                    if isinstance(child, ast.ClassDef) and any(_dotted(b, aliases) in TK for b in child.bases):
                        found.add(f"{rel}:{name}")
                elif isinstance(child, ast.Call) and _dotted(child.func, aliases) in TK:
                    found.add(f"{rel}:{owner or '<module>'}")
                visit(child, name)
        visit(tree, "")
    return found


def screens(root=ROOT):
    """Every screen the source holds, by name."""
    acts = _literal(root, "app/qt/settings_catalog.py", "ACTS") or ()
    tools = _literal(root, "app/qt/settings_tools_strings.py", "TOOLS") or ()
    return (_qt_screens(root) | _tk_screens(root) | set(_walk(root, "templates", ".html"))
            | {f"settings › {c}" for _act, chapters in acts for c in chapters} | {f"tools › {t}" for t in tools})


def count_files(root=ROOT):
    """The files a count test lives in: `test_wc_*.py` of the window's suite and of the public modules'."""
    out = []
    for folder in ["tests/qt"] + [f"modules/{m}/tests" for m in MODULES]:
        full = os.path.join(root, folder)
        if os.path.isdir(full):
            out += [f"{folder}/{n}" for n in sorted(os.listdir(full)) if n.startswith("test_wc_") and n.endswith(".py")]
    return out


def counted(root=ROOT):
    """({screen: {the moves a test counts}}, [what a decorator says wrongly])."""
    out, wrong = {}, []
    for rel in count_files(root):
        for f in (n for n in _statements(_parse(root, rel)) if isinstance(n, ast.FunctionDef)):
            for d in f.decorator_list:
                if not (isinstance(d, ast.Call) and ast.unparse(d.func).rsplit(".", 1)[-1] == "counts"):
                    continue
                words = [a.value if isinstance(a, ast.Constant) else None for a in d.args]
                if len(words) < 2 or None in words or set(words[1:]) - set(MOVES):
                    wrong.append(f"{rel}::{f.name}: counts(…) takes the screen's name, then its moves "
                                 f"({', '.join(MOVES)}), each written out")
                    continue
                moves = set(words[1:]) | ({"scroll"} if any(k.arg == "still" for k in d.keywords) else set())
                out.setdefault(words[0], set()).update(moves)
    return out, wrong
