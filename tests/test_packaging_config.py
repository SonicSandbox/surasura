"""S3.1 rows 3.1.1 (D15-D18): the build's one configuration, read by the spec and the packager, and the checks a build
must pass. The spec is parsed (ast) or executed with PyInstaller's build steps stubbed, never run for real; the
post-build checks run on small folders shaped like a built program."""
import ast
import functools
import hashlib
import json
import os
import sys
import types
from unittest.mock import patch

import pytest

import package_app
from tests.flake_lints import as_read

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = os.path.join(PROJECT, "packaging", "Surasura.spec")
UPDATER_SPEC = os.path.join(PROJECT, "packaging", "updater.spec")
CONFIG = os.path.join(PROJECT, "packaging", "build_config.json")


def _source(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


@pytest.fixture(autouse=True)
def _tsubasa_as_pinned(monkeypatch):
    """The build's tsubasa gates (T1 B) see the pinned tsubasa-sync installed and a whole tsubasa.exe, so each test
    below proves its own step; tests/test_tsubasa_bundle.py proves the gates."""
    pin = package_app.tsubasa_pin()
    monkeypatch.setattr(package_app, "tsubasa_installed", lambda: pin)
    monkeypatch.setattr(package_app, "tsubasa_version_of", lambda exe: (0, f"tsubasa {pin}"))


def _dispatch_targets():
    """Every module app_entry.py's main() and _qt_window() import to run a command (`from app import analyzer` ->
    app.analyzer, `from app.qt import shell` -> app.qt.shell, `from app import main as dashboard` -> app.main)."""
    tree = ast.parse(_source(os.path.join(PROJECT, "app_entry.py")))
    targets = set()
    for func in tree.body:
        if isinstance(func, ast.FunctionDef) and func.name in ("main", "_qt_window"):
            for node in ast.walk(func):
                if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in ("app", "modules"):
                    targets.update(f"{node.module}.{alias.name}" for alias in node.names)
    return targets


def _spec_hiddenimports():
    """Every string the spec puts into `hiddenimports`: its list, each `+=` and each `.append(...)`."""
    names = set()
    for node in ast.walk(ast.parse(_source(SPEC))):
        value = None
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "hiddenimports"
                                                for t in node.targets):
            value = node.value
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name) and node.target.id == "hiddenimports":
            value = node.value
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "append" \
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "hiddenimports":
            value = node.args[0] if node.args else None
        if value is not None:
            names.update(c.value for c in ast.walk(value) if isinstance(c, ast.Constant) and isinstance(c.value, str))
    return names


# --- the dispatch table -> hiddenimports (D17) ----------------------------------------------------------------------------

def test_every_dispatch_target_is_a_hidden_import():
    targets = _dispatch_targets()
    # A guard on the guard: the parse found the table (a renamed function would find nothing and pass).
    assert {"app.analyzer", "app.library_store", "app.arrivals_worker", "app.qt.shell", "app.main",
            "modules.junban.patterns_build"} <= targets
    missing = targets - _spec_hiddenimports()
    assert not missing, f"app_entry.py dispatches to modules the spec doesn't name in hiddenimports: {sorted(missing)}"


def test_the_2x_import_and_the_graduatedlist_merge_ride_in_the_build():
    # The window's first-run page imports both inside a function, and app_entry.py dispatches to neither, so the table
    # test above can't see them: row 3.1.9b's frozen build had neither in its bundle.
    for module in ("app.import_2x", "app.graduated_merge"):
        assert os.path.isfile(os.path.join(PROJECT, *module.split(".")) + ".py"), module
        assert module in _spec_hiddenimports(), f"{module} is not in Surasura.spec's hiddenimports"


def test_the_window_and_its_qt_modules_are_named_and_the_cli_keeps_excluding_pyqt6():
    source = _source(SPEC)
    names = _spec_hiddenimports()
    assert "app.qt.shell" in names and "PyQt6.sip" in names
    cli = source[source.index("cli_a = Analysis("):source.index("cli_pyz = PYZ(")]
    assert "'PyQt6'" in cli


# --- what app/ loads by a name -> the spec names it (3.0.18 cut 2: the built journey page hid five controls) ------------

# The calls under app/ that load a module named by a variable ("<file>:<function>"), and the names each one loads: a new
# one fails the test below until it is added here, with where its names are.
BY_VARIABLE = {
    "app/services/journey_door.py:resolve":           # the door's routes, its `state` readers and `hello`'s stamp
        lambda: [m for m, _fn in list(_literal("app/services/journey_door.py", "ROUTES").values())
                 + list(_literal("app/services/journey_door.py", "READERS").values())]
                + [_literal("app/services/journey_door.py", "RENDER_STAMP")[0]],
    "app/qt/bridge.py:warm_worker_types":             # PyQt6's own modules (the window's Qt test above)
        lambda: [m for m, _names in _literal("app/qt/bridge.py", "WORKER_QT")],
    "app/settings_manager.py:_optional_module_defaults":  # the optional modules: packaging/build_config.json decides
        lambda: _literal("app/settings_manager.py", "_OPTIONAL_MODULE_NAMES"),
}


def _literal(rel, name):
    """The literal `rel` assigns to `name` at its top level (read, never imported)."""
    for node in ast.parse(_source(os.path.join(PROJECT, rel))).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{rel} assigns no {name} at its top level")


def _loads_by_name():
    """Every `importlib.import_module(...)` / `__import__(...)` under app/ -> (names, packages, sites): a string's
    module; an f-string's package (`f"app.connect.{module}"` -> app.connect: any module in it); and "<file>:<function>"
    of each call whose name is a variable."""
    names, packages, sites = set(), set(), set()

    class Loads(ast.NodeVisitor):
        def __init__(self, rel, tree):
            self.rel, self.where = rel, ["<module>"]
            self.loaders = {"import_module", "__import__"} | {   # (`from importlib import import_module as load`)
                a.asname for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "importlib"
                for a in n.names if a.name == "import_module" and a.asname}

        def visit_FunctionDef(self, node):
            self.where.append(node.name)
            self.generic_visit(node)
            self.where.pop()

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Call(self, node):
            f = node.func
            called = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None
            args = list(node.args) + [k.value for k in node.keywords if k.arg in ("name", "package")]
            if called in self.loaders and args:
                arg = args[0]
                package = args[1] if called != "__import__" and len(args) > 1 else None
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.startswith(".") \
                        and isinstance(package, ast.Constant) and isinstance(package.value, str):
                    names.add(package.value + arg.value)              # (a relative name and its package)
                elif isinstance(arg, ast.Constant) and isinstance(arg.value, str) and not arg.value.startswith("."):
                    names.add(arg.value)
                elif isinstance(arg, ast.JoinedStr) and arg.values and isinstance(arg.values[0], ast.Constant) \
                        and arg.values[0].value.endswith("."):
                    packages.add(arg.values[0].value[:-1])
                else:
                    sites.add(f"{self.rel}:{self.where[-1]}")
            self.generic_visit(node)

    for root, _dirs, files in os.walk(os.path.join(PROJECT, "app")):
        for file in files:
            if file.endswith(".py"):
                path = os.path.join(root, file)
                source = _source(path)
                seen = as_read(source)
                if "import_module" not in seen and "__import__" not in seen:
                    continue                    # (no loader named, none aliased: parsed only where a load may be)
                tree = ast.parse(source)
                Loads(os.path.relpath(path, PROJECT).replace(os.sep, "/"), tree).visit(tree)
    return names, packages, sites


def _package_modules(package):
    """Every module in `package`'s folder (the package itself included), as import names."""
    out = set()
    for root, _dirs, files in os.walk(os.path.join(PROJECT, *package.split("."))):
        for file in files:
            if file.endswith(".py"):
                rel = os.path.relpath(os.path.join(root, file[:-3]), PROJECT)
                out.add(rel.replace(os.sep, ".").replace(".__init__", ""))
    return out


def test_every_module_app_loads_by_name_is_named_by_the_spec(tmp_path):
    """3.0.18's second cut: the journey door loads its routes' modules by name (journey_door.ROUTES), which PyInstaller
    can't follow, and the spec named three of them nowhere, so the built journey page hid Swap, Add now, the clip on
    an .mkv line, word audio and pre-studied while every test from source passed. Every `app` module app/ loads by a
    name (a string, a variable's table in BY_VARIABLE, every module of an f-string's package) is in the main program's
    hiddenimports, read from the spec executed on this tree (PyInstaller's steps stubbed, nothing built)."""
    names, packages, sites = _loads_by_name()
    assert not sites - set(BY_VARIABLE), \
        f"app/ loads a module named by a variable: add each to BY_VARIABLE: {sorted(sites - set(BY_VARIABLE))}"
    assert not set(BY_VARIABLE) - sites, f"BY_VARIABLE names a call app/ no longer makes: {sorted(set(BY_VARIABLE) - sites)}"
    for site in sites:
        names.update(BY_VARIABLE[site]())
    for package in packages:
        if package == "app" or package.startswith("app."):
            names.update(_package_modules(package))
    wanted = {n for n in names if n == "app" or n.startswith("app.")}
    # (the door's own: an empty scan would pass without them)
    assert {"app.connect.door_routes", "app.services.prestudied", "app.journey_render"} <= wanted
    if not __import__("importlib.util").util.find_spec("PyQt6"):
        wanted = {n for n in wanted if not n.startswith("app.qt")}    # (no PyQt6: the spec builds no window)
    main = _run_spec(tmp_path, None, None, root=PROJECT)[0]
    missing = wanted - set(main["hiddenimports"])
    assert not missing, f"app/ loads these by name and the spec doesn't name them in hiddenimports: {sorted(missing)}"



def test_ukai_rides_in_the_program_and_an_install_clears_an_older_ones_files(tmp_path):
    """UKAI-SETUP (3.0.28): Ukai ships inside Surasura (`vendor/ukai` + its record; *Set up Ukai* copies it to a folder
    that stays put). The spec bundles the folder whole as `_internal/vendor`, the build counts it in the app's part
    (it changes with Surasura), and Setup clears an older install's copy first, as it does the samples."""
    main = _run_spec(tmp_path, None, None, root=PROJECT)[0]
    vendor = [dest for src, dest in main["datas"] if os.path.normpath(src) == os.path.join(PROJECT, "vendor")]
    assert vendor == ["vendor"]
    assert os.path.isfile(os.path.join(PROJECT, "vendor", "ukai", "manifest.json"))
    assert os.path.isfile(os.path.join(PROJECT, "vendor", "ukai.json"))
    parts = package_app.load_build_config()["parts"]
    assert package_app.part_of("_internal/vendor/ukai/manifest.json", parts) == "app"
    assert 'Type: filesandordirs; Name: "{app}\\_internal\\vendor"' in _source(os.path.join(PROJECT, "packaging",
                                                                                           "surasura.iss"))


def test_ukais_half_is_named_whole_by_the_spec_when_its_folder_is_here(tmp_path):
    """UKAI-SETUP (3.0.28): the door listens for Ukai once the learner chose it, and finds Ukai's half by name
    (`door.ukai_on`: find_spec("modules.ukai")); the window reaches it only from inside functions. So the spec names
    every module of `modules/ukai` (never its tests) when the build config bundles it and the folder is here — or the
    built door would never listen. A tree without the folder leaves it out, as it does Koe."""
    main, cli, _tsubasa = _run_spec(tmp_path, None, None, root=PROJECT)
    here = os.path.join(PROJECT, "modules", "ukai")
    if os.path.isdir(here):
        wanted = {"modules.ukai"} | {"modules.ukai." + n[:-3] for n in os.listdir(here) if n.endswith(".py")} - \
            {"modules.ukai.__init__"}
        assert {"modules.ukai.subtitles", "modules.ukai.youtube"} <= wanted     # (an empty scan would pass)
        assert wanted <= set(main["hiddenimports"])
        assert "modules.ukai" not in main["excludes"]
        assert not [m for m in main["hiddenimports"] if m.startswith("modules.ukai.tests")]
        assert os.path.join("modules", "ukai", "tests") in package_app._included_module_test_dirs(
            package_app.load_build_config()["modules"]) or not os.path.isdir(os.path.join(here, "tests"))
    else:
        assert "modules.ukai" in main["excludes"]
    # Named off in the build config: left out of both programs even with its folder there, nothing of it named.
    config = json.loads(_source(CONFIG))
    config["modules"]["ukai"] = False
    folder = tmp_path / "off" / "project" / "modules" / "ukai"          # (`_run_spec` builds its project there)
    folder.mkdir(parents=True)
    (folder / "__init__.py").write_text("# 鵜\n", encoding="utf-8")
    main, cli, _tsubasa = _run_spec(tmp_path / "off", config, {})
    assert "modules.ukai" in main["excludes"] and "modules.ukai" in cli["excludes"]
    assert not [m for m in main["hiddenimports"] if m.startswith("modules.ukai")]

# --- UPX off everywhere (D15, E12) ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("spec", [SPEC, UPDATER_SPEC], ids=["Surasura.spec", "updater.spec"])
def test_upx_is_off_in_every_build_step(spec):
    upx = [kw.value for node in ast.walk(ast.parse(_source(spec))) if isinstance(node, ast.Call)
           for kw in node.keywords if kw.arg == "upx"]
    assert upx and all(isinstance(v, ast.Constant) and v.value is False for v in upx)


@pytest.mark.parametrize("spec", [SPEC, UPDATER_SPEC], ids=["Surasura.spec", "updater.spec"])
def test_every_exe_and_collect_names_upx_off_itself(spec):
    """PyInstaller refuses --noupx beside a .spec file (a makespec option), so the spec is the one switch: every EXE
    and COLLECT says upx=False in so many words, never left to a default, so a UPX on PATH is never used (E12)."""
    calls = [node for node in ast.walk(ast.parse(_source(spec))) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id in ("EXE", "COLLECT")]
    assert calls and all(any(kw.arg == "upx" for kw in call.keywords) for call in calls)


# --- no settings.json read by the build (D15) -------------------------------------------------------------------------------

def test_the_spec_names_no_settings_json():
    strings = [n.value for n in ast.walk(ast.parse(_source(SPEC))) if isinstance(n, ast.Constant)
               and isinstance(n.value, str)]
    assert "build_config.json" in strings
    assert not [s for s in strings if "settings.json" in s]


def _run_spec(tmp_path, config, settings, binaries=(), collected=None, root=None):
    """The whole spec executed in a scratch project (PyInstaller's steps stubbed, recording every Analysis). `binaries`:
    the (dest, source, kind) entries the main Analysis finds; `collected` (a list) gets what COLLECT is handed. `root`:
    a project to execute it on as it is (this repo: nothing is written there; `config` and `settings` unused)."""
    if root is not None:
        return _exec_spec(root, binaries, collected)
    root = tmp_path / "project"
    (root / "app").mkdir(parents=True)
    (root / "packaging").mkdir()
    (root / "app" / "__init__.py").write_text(_source(os.path.join(PROJECT, "app", "__init__.py")), encoding="utf-8")
    (root / "modules" / "koe").mkdir(parents=True)
    (root / "app" / "qt").mkdir()
    (root / "app" / "qt" / "__init__.py").write_text("", encoding="utf-8")
    (root / "app" / "qt" / "shell.py").write_text("# 窓\n", encoding="utf-8")
    if config is not None:
        (root / "packaging" / "build_config.json").write_text(json.dumps(config), encoding="utf-8")
    (root / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    return _exec_spec(root, binaries, collected)


def _exec_spec(root, binaries, collected):
    analyses = []

    class _Analysis:
        def __init__(self, scripts, **kw):
            analyses.append(kw)
            self.pure, self.scripts, self.datas = [], [], kw["datas"]
            self.binaries = list(binaries) if len(analyses) == 1 else []

    hooks = types.ModuleType("PyInstaller.utils.hooks")
    hooks.collect_all = lambda name: ([], [], [])
    fakes = {"PyInstaller": types.ModuleType("PyInstaller"), "PyInstaller.utils": types.ModuleType("PyInstaller.utils"),
             "PyInstaller.utils.hooks": hooks}
    code = compile(_source(SPEC), "Surasura.spec", "exec")
    here = os.getcwd()
    os.chdir(root)
    try:
        with patch.dict(sys.modules, fakes):
            exec(code, {"Analysis": _Analysis, "PYZ": lambda *a, **k: None, "EXE": lambda *a, **k: None,
                        "COLLECT": lambda *a, **k: [] if collected is None else collected.extend(a),
                        "__name__": "__main__"})
    finally:
        os.chdir(here)
    return analyses


def test_a_settings_json_that_enables_everything_changes_nothing(tmp_path):
    """The build machine's settings.json (every 2.x build toggle on) bundles nothing the build config leaves out."""
    config = json.loads(_source(CONFIG))
    config["modules"].update(junban=False, youtube_downloader=False, koe=False)
    main, _cli, _tsubasa = _run_spec(tmp_path, config, {"enable_junban": True, "enable_youtube_transcripts": True,
                                               "enable_youtube_preview": True, "enable_reels": True})
    for module in ("modules.junban", "modules.youtube_downloader", "modules.koe", "modules.reels",
                   "modules.immersion_architect"):
        assert module in main["excludes"]
    assert "modules.junban.patterns_build" not in main["hiddenimports"]


def test_the_shipped_config_bundles_junban_and_youtube_and_leaves_koe_out(tmp_path):
    """2.5.0 shipped junban, koe and youtube_downloader; from the 2.9 alpha and 3.0 on Koe is left out (Sonic
    2026-10-23: its code stays in the private repo), even with its folder present, as `_run_spec` makes it."""
    main, cli, _tsubasa = _run_spec(tmp_path, json.loads(_source(CONFIG)), {})
    for module in ("modules.junban", "modules.youtube_downloader"):
        assert module not in main["excludes"]
    for module in ("modules.koe", "modules.reels", "modules.immersion_architect"):
        assert module in main["excludes"] and module in cli["excludes"]
    assert "modules.junban.patterns_build" in main["hiddenimports"]


def test_no_build_config_bundles_no_optional_module(tmp_path):
    main, _cli, _tsubasa = _run_spec(tmp_path, None, {"enable_junban": True})
    for module in ("modules.junban", "modules.youtube_downloader", "modules.koe", "modules.reels"):
        assert module in main["excludes"]


@pytest.mark.skipif(not __import__("importlib.util").util.find_spec("PyQt6"), reason="PyQt6 is not installed")
def test_the_window_gets_five_qt_modules_and_their_licences(tmp_path):
    main, cli, _tsubasa = _run_spec(tmp_path, json.loads(_source(CONFIG)), {})
    kept = {"PyQt6.QtCore", "PyQt6.QtGui", "PyQt6.QtWidgets", "PyQt6.QtNetwork", "PyQt6.QtSvg"}
    assert kept <= set(main["hiddenimports"]) and not kept & set(main["excludes"])
    for unused in ("PyQt6.QtQml", "PyQt6.QtQuick", "PyQt6.QtMultimedia", "PyQt6.QtPdf", "PyQt6.uic"):
        assert unused in main["excludes"]
    assert {"app.qt", "app.qt.shell"} <= set(main["hiddenimports"])
    # The licence texts are no spec's: package_app.py copies every bundled part's after the freeze (step 3b), so the
    # spec puts none into the program (two copies of PyQt6's would ride under two names).
    assert not [dest for _src, dest in main["datas"] if dest.startswith("licenses")]
    assert "PyQt6" in cli["excludes"]


def test_the_qt_files_the_window_never_uses_are_left_out_of_the_program(tmp_path):
    """Minato-SM: Qt6Pdf.dll, the image plugin that reads a PDF through it and Mesa's software OpenGL never reach the
    program (their components — PDFium, Mesa, LLVM — are in no notice it ships); every other Qt file still does, in
    whatever case PyInstaller writes its name."""
    found = [(os.path.join("PyQt6", "Qt6", *rel.split("/")), "C:/site/" + rel, "BINARY") for rel in (
        "bin/Qt6Core.dll", "bin/Qt6Gui.dll", "bin/Qt6Pdf.dll", "bin/opengl32sw.dll", "bin/Qt6Svg.dll",
        "plugins/imageformats/qpdf.dll", "plugins/imageformats/qwebp.dll", "plugins/imageformats/QGIF.DLL",
        "plugins/platforms/qwindows.dll")]
    found.append((os.path.join("PyQt6", "Qt6", "bin", "QPDF.DLL"), "C:/elsewhere/QPDF.DLL", "BINARY"))
    found.append(("opengl32sw.dll", "C:/another/opengl32sw.dll", "BINARY"))   # not Qt's: qt_never_bundle leaves it be
    collected = []
    _run_spec(tmp_path, json.loads(_source(CONFIG)), {}, binaries=found, collected=collected)
    main_binaries = collected[1]                        # COLLECT(exe, a.binaries, a.datas, cli_exe, …)
    kept = sorted(os.path.basename(dest) for dest, _src, _kind in main_binaries)
    assert kept == ["QGIF.DLL", "Qt6Core.dll", "Qt6Gui.dll", "Qt6Svg.dll", "opengl32sw.dll", "qwebp.dll",
                    "qwindows.dll"]


# --- build_config.json's shape ------------------------------------------------------------------------------------------

def test_the_build_config_reads_and_carries_the_floors():
    config = package_app.load_build_config()
    assert config["modules"] == {"junban": True, "koe": False, "youtube_downloader": True, "reels": False,
                                 "immersion_architect": False, "irodori": True,   # Iro-AA: bundled, off at runtime
                                 "ukai": True}                                     # UKAI-SETUP: the door's Ukai half
    assert config["python_min"] == "3.11.4" and config["sqlite_min"] == "3.51.3"
    assert config["upx"] is False
    assert config["qt_modules"] == ["QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtSvg"]
    assert config["qt_never_bundle"] == ["Qt6Pdf.dll", "qpdf.dll", "opengl32sw.dll"]
    assert config["data_name"] == "Surasura"
    assert [p["name"] for p in config["parts"]] == ["app", "qt", "dict", "tsubasa", "runtime"]
    assert config["parts"][-1]["paths"] == [""]


def test_the_vendored_sqlite_is_the_recorded_one_and_its_readme_says_where_from():
    config = package_app.load_build_config()
    dll = os.path.join(PROJECT, *config["sqlite_dll"].split("/"))
    assert package_app._sha256(dll) == config["sqlite_dll_sha256"]
    readme = _source(os.path.join(PROJECT, "packaging", "sqlite", "README.md"))
    assert config["sqlite_dll_sha256"] in readme and "https://sqlite.org/" in readme
    version = package_app.sqlite_version_of(dll)
    assert version and version in readme
    assert package_app._version_tuple(version) >= package_app._version_tuple(config["sqlite_min"])


@pytest.mark.parametrize("change", [
    {"modules": {"junban": True}},
    {"upx": True},
    {"python_min": "three"},
    {"data_name": "../Surasura"},
    {"data_name": "スラスラ"},
    {"qt_modules": []},
    {"never_bundle": []},
    {"never_bundle": ["py test"]},
    {"qt_never_bundle": None},
    {"qt_never_bundle": ["Qt6Pdf"]},                                 # a file name, never a module's
    {"qt_never_bundle": ["imageformats/qpdf.dll"]},                  # a name, never a path
    {"parts": [{"name": "app", "paths": ["Surasura.exe"]}]},          # no catch-all last
    {"release": {"min_from": "3.0.0"}},
])
def test_a_wrong_build_config_stops_the_build(tmp_path, change):
    config = json.loads(_source(CONFIG))
    config.update(change)
    path = tmp_path / "build_config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(ValueError):
        package_app.load_build_config(str(path))


def test_each_program_file_falls_in_its_part():
    parts = package_app.load_build_config()["parts"]
    cases = {"Surasura.exe": "app", "updater.exe": "app", "_internal/base_library.zip": "app",
             "_internal/templates/journey/page.html": "app", "_internal/build_stamp.json": "app",
             "_internal/PyQt6/Qt6/bin/Qt6Core.dll": "qt",
             "_internal/licenses/PyQt6-6.11.0/licenses/LICENSE": "app", "_internal/licenses/INDEX.txt": "app",
             "_internal/unidic_lite/dicdir/sys.dic": "dict", "_internal/jieba/dict.txt": "dict",
             "_internal/defaults/ja/frequency_list_ja_global50k.csv": "dict",
             "tsubasa.exe": "tsubasa", "_internal/tsubasa/data/aliases.tsv.gz": "tsubasa",
             "_internal/numpy/core/_multiarray_umath.cp311-win_amd64.pyd": "runtime",
             "_internal/sqlite3.dll": "runtime", "_internal/python311.dll": "runtime",
             "_internal/templatesX/a.html": "runtime"}                  # a folder rule matches the folder only
    assert {path: package_app.part_of(path, parts) for path in cases} == cases


# --- the post-build checks (D15-D18): `python package_app.py --check dist\Surasura` ----------------------------------------

@functools.lru_cache(maxsize=None)
def _bundle(x2=True):
    """certifi's own bundle cut to two roots (PEM): ISRG Root X2 and another one; without X2: the other one alone."""
    import certifi
    import hashlib
    import ssl
    from app import tls
    x2_root, other = None, None
    for root in tls.roots_in(certifi.where()):
        if hashlib.sha256(root).hexdigest() == package_app.ISRG_ROOT_X2:
            x2_root = root
        else:
            other = root
    return "# 公的なルート\n" + "".join(map(ssl.DER_cert_to_PEM_cert, [other] + [x2_root] * x2))


def _program(tmp_path, qt=True, licences=True):
    folder = tmp_path / "Surasura"
    internal = folder / "_internal"
    internal.mkdir(parents=True)
    for exe in package_app.PROGRAM_EXES:
        (folder / exe).write_bytes(b"MZ")
    config = package_app.load_build_config()
    (internal / "sqlite3.dll").write_bytes(open(os.path.join(PROJECT, *config["sqlite_dll"].split("/")), "rb").read())
    package_app.write_build_stamp(str(folder), "3.0.0", "20261012T000000Z-0a1b2c3d", "Surasura", "0123456789abcdef")
    (internal / "certifi").mkdir()
    (internal / "certifi" / "cacert.pem").write_text(_bundle(), encoding="utf-8")
    for name in package_app.OWN_LICENCE_FILES:                  # Surasura's own licence files, as step 3 copies them
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(open(os.path.join(PROJECT, *name.split("/")), "rb").read())
    if qt:
        (internal / "PyQt6").mkdir()
        for module in ("QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtSvg"):
            (internal / "PyQt6" / f"{module}.pyd").write_bytes(b"MZ")
        (internal / "PyQt6" / "sip.cp311-win_amd64.pyd").write_bytes(b"MZ")
    if licences:                                    # step 3b, from the made-up site-packages (FAKE_SITE)
        assert package_app.gather_licences(str(folder)) == []
    return folder, config


def fake_dist(site, name, version, files, licence="MIT", top=None):
    """A distribution installed in `site` as pip leaves it: <name>-<version>.dist-info with METADATA and a RECORD that
    lists `files` {relative path: text} (written too) and the dist-info's own two. -> the dist-info folder."""
    info = f"{name.replace('-', '_')}-{version}.dist-info"
    (site / info).mkdir(parents=True)
    (site / info / "METADATA").write_text(f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\n"
                                          f"License-Expression: {licence}\n", encoding="utf-8")
    rows = [f"{info}/METADATA,,", f"{info}/RECORD,,"]
    for rel, text in files.items():
        rel = rel.replace("{info}", info)
        if not rel.startswith(".."):                # a script outside site-packages: in the RECORD only
            (site / rel).parent.mkdir(parents=True, exist_ok=True)
            (site / rel).write_text(text, encoding="utf-8")
        rows.append(f"{rel},,")
    (site / info / "RECORD").write_text("\n".join(rows) + "\n", encoding="utf-8")
    return site / info


# The five Qt modules `_program` puts in a program, as the fake PyQt6 wheel installs them: its binaries are the site's.
QT_PYDS = {f"PyQt6/{m}.pyd": "MZ" for m in ("QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtSvg")}


@pytest.fixture(scope="session")
def fake_site(tmp_path_factory):
    """The build Python's site-packages in miniature: PyQt6, Qt and sip as their wheels install them (their licence
    texts in the dist-info), what `_program`'s stand-in programs carry."""
    site = tmp_path_factory.mktemp("site-packages")
    fake_dist(site, "PyQt6", "6.11.0", {**QT_PYDS, "PyQt6/__init__.py": "", "{info}/licenses/LICENSE":
                                        "GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n"}, "GPL-3.0-only")
    fake_dist(site, "PyQt6-Qt6", "6.11.2", {"PyQt6/Qt6/bin/Qt6Core.dll": "MZ", "{info}/LICENSE":
                                            "GNU LESSER GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n"}, "LGPL v3")
    fake_dist(site, "PyQt6_sip", "13.13.0", {"PyQt6/sip.cp311-win_amd64.pyd": "MZ",
                                             "{info}/licenses/LICENSE": "BSD 2-Clause License\n"}, "BSD-2-Clause")
    fake_dist(site, "pyinstaller", "6.18.0", {"PyInstaller/__init__.py": "", "{info}/licenses/COPYING.txt":
                                              "GNU GENERAL PUBLIC LICENSE\nVersion 2, June 1991\n"}, "GPL-2.0-or-later")
    fake_dist(site, "certifi", "2026.10.23", {"certifi/__init__.py": "", "certifi/cacert.pem": _bundle(),
                                              "{info}/licenses/LICENSE": "Mozilla Public License 2.0\n"}, "MPL-2.0")
    return site


@pytest.fixture(autouse=True)
def _stand_in_archives(monkeypatch, fake_site):
    """`_program`'s programs are two-byte stand-ins, not PyInstaller archives: they freeze no module unless a test
    says otherwise (FROZEN[exe name] = {module names}); the real reader is tested on its own below. The licence texts
    come from a made-up site-packages (`fake_site`), never this Python's: a test reads the same parts everywhere; so
    do the binaries a program may carry (`fake_site`, and the repo's packaging/ for the vendored SQLite).
    Surasura.exe reads as an archive of Surasura's own (so its PyInstaller bootloader's licence is gathered too)."""
    FROZEN.clear()
    FROZEN["Surasura.exe"] = {"app", "app.analyzer"}
    monkeypatch.setattr(package_app, "frozen_modules", lambda exe: set(FROZEN.get(os.path.basename(exe), ())))
    monkeypatch.setattr(package_app, "archive_modules", lambda exe: set(FROZEN.get(os.path.basename(exe), ())))
    monkeypatch.setattr(package_app, "LICENCE_SITE", [str(fake_site)])
    monkeypatch.setattr(package_app, "BINARY_ROOTS", [str(fake_site), os.path.join(PROJECT, "packaging")])


@pytest.fixture(autouse=True)
def _read_once(monkeypatch):
    """Two slow answers that can't change during a run are the real ones, asked once: this tree's data formats (~35,000
    lines parsed for every stubbed build) and the version a sqlite3.dll reports (a fresh Python for each program; the
    same bytes give the same answer, other bytes are asked anew). They were half of this file's time in --guards."""
    monkeypatch.setattr(package_app, "_data_formats", lambda: dict(_formats()))
    monkeypatch.setattr(package_app, "sqlite_version_of", _sqlite_version_of)


@functools.lru_cache(maxsize=None)
def _formats():
    return _REAL_DATA_FORMATS()


def _sqlite_version_of(dll):
    try:
        with open(dll, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return _REAL_SQLITE_VERSION_OF(dll)
    if not _VERSIONS.get(digest):                      # (None, a question that timed out too, is asked again)
        _VERSIONS[digest] = _REAL_SQLITE_VERSION_OF(dll)
    return _VERSIONS[digest]


_VERSIONS = {}                                         # a sqlite3.dll's sha256 -> the version it reports
_REAL_DATA_FORMATS, _REAL_SQLITE_VERSION_OF = package_app._data_formats, package_app.sqlite_version_of
FROZEN = {}
_REAL_FROZEN_MODULES = package_app.frozen_modules      # taken at import, before the fixture
_REAL_ARCHIVE_MODULES = package_app.archive_modules    # what the real frozen_modules reads with


def _restamp(folder, change):
    path = folder / "_internal" / "build_stamp.json"
    stamp = json.loads(path.read_text(encoding="utf-8"))
    change(stamp)
    path.write_text(json.dumps(stamp), encoding="utf-8")


def test_a_whole_program_passes_every_check(tmp_path):
    folder, config = _program(tmp_path)
    failures, facts = package_app.check_program(str(folder), config)
    assert failures == []
    assert facts["exes"] == ["Surasura.exe", "surasura-cli.exe", "tsubasa.exe", "updater.exe"]
    assert package_app._version_tuple(facts["sqlite"]) >= (3, 51, 3)
    assert facts["stamp"] == {"version": "3.0.0", "build_id": "20261012T000000Z-0a1b2c3d", "data_name": "Surasura",
                              "install_shape": "0123456789abcdef"}
    assert facts["roots"] == "certifi 2026.10.23, 2 roots"


def _qt_file(folder, rel):
    path = folder / "_internal" / "PyQt6" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"MZ")


def _roots(folder):
    return folder / "_internal" / "certifi" / "cacert.pem"


def _rewrite(path, change):
    path.write_text(change(path.read_text(encoding="utf-8")), encoding="utf-8")


@pytest.mark.parametrize("damage, expected", [
    (lambda f: (f / "Setup.exe").write_bytes(b"MZ"), "programs at the top"),
    (lambda f: (f / "updater.exe").unlink(), "programs at the top"),
    (lambda f: (f / "tsubasa.exe").unlink(), "programs at the top"),          # T1 B: tsubasa ships in every build
    (lambda f: (f / "Surasura.exe").rename(f / "surasura.exe"), "programs at the top"),
    (lambda f: (f / "settings.json").write_text("{}", encoding="utf-8"), "library"),
    (lambda f: (f / "User Files").mkdir(), "library"),
    (lambda f: (f / "data").mkdir(), "library"),
    (lambda f: (f / "results").mkdir(), "library"),
    (lambda f: (f / "_internal" / "PyQt6" / "QtWebEngineCore.pyd").write_bytes(b"MZ"), "doesn't use"),
    (lambda f: (f / "_internal" / "sqlite3.dll").write_bytes(b"not a dll"), "sqlite3.dll"),
    # A DLL from the build machine's PATH (Git for Windows' OpenSSL for Qt), a Qt module that isn't the wheel's.
    (lambda f: (f / "_internal" / "libssl-3-x64.dll").write_bytes(b"MZ"), "no copy of a file"),
    (lambda f: (f / "_internal" / "PyQt6" / "QtCore.pyd").write_bytes(b"MZ patched"), "no copy of a file"),
    # pytest frozen in (numpy.testing, pandas._testing and anyio name it inside functions).
    (lambda f: FROZEN.__setitem__("surasura-cli.exe", {"_pytest", "_pytest.outcomes"}), "never_bundle"),
    (lambda f: (f / "_internal" / "build_stamp.json").write_text('{"version": "3.0.0"}', encoding="utf-8"), "stamp"),
    # An earlier 3.x's stamp (no install shape), and a shape that isn't 16 hex: the update check couldn't compare it.
    (lambda f: _restamp(f, lambda s: s.pop("install_shape")), "stamp"),
    (lambda f: _restamp(f, lambda s: s.update(install_shape="0123456789ABCDEF")), "stamp"),
    (lambda f: _restamp(f, lambda s: s.update(install_shape="0123456789abcde")), "stamp"),
    # The real data name in another case: on Windows its folders are the real install's.
    (lambda f: _restamp(f, lambda s: s.update(data_name="surasura")), "stamp"),
    # A top-level entry no update owns: the next one-click update would leave it behind (U-S2 / IK-8).
    (lambda f: (f / "LICENSE.txt").write_text("MIT\n", encoding="utf-8"), "OWNED_ENTRIES"),
    (lambda f: (f / "plugins" / "語彙").mkdir(parents=True), "OWNED_ENTRIES"),
    # Qt files the window never uses (Minato-SM): the notices file lists none of what they carry (PDFium, Mesa).
    (lambda f: _qt_file(f, "Qt6/plugins/imageformats/qpdf.dll"), "qt_never_bundle"),
    (lambda f: _qt_file(f, "Qt6/bin/Qt6Pdf.dll"), "qt_never_bundle"),
    (lambda f: _qt_file(f, "Qt6/bin/OPENGL32SW.DLL"), "qt_never_bundle"),
    # Qt's own third-party notices: gone from PyQt6-Qt6's row, or written for another Qt than the one carried.
    (lambda f: _rewrite(f / "_internal" / "licenses" / "INDEX.txt",
                        lambda t: t.replace(", PyQt6-Qt6-6.11.2/Qt-third-party-notices.txt", "")), "names no Qt-third"),
    (lambda f: _rewrite(f / "_internal" / "licenses" / "PyQt6-Qt6-6.11.2" / "Qt-third-party-notices.txt",
                        lambda t: t.replace("Qt 6.11.2 ", "Qt 6.10.1 ", 1)), "written for Qt 6.10.1"),
    # The public roots of its secure calls (TLS-ROOTS): gone, empty, torn, another certificate in GitHub's root's
    # place, or certifi's module missing from a program that calls: each would be Windows' store alone, silently.
    (lambda f: _roots(f).unlink(), "can't be read"),
    (lambda f: _roots(f).write_text("", encoding="utf-8"), "can't be read"),
    (lambda f: _roots(f).write_text(_bundle().replace("MII", "語II"), encoding="utf-8"), "can't be read"),
    (lambda f: _roots(f).write_text(_bundle() + _bundle()[:-40], encoding="utf-8"), "cut short: 4 certificates begin"),
    (lambda f: _roots(f).write_text(_bundle(x2=False), encoding="utf-8"), "holds no ISRG Root X2"),
    (lambda f: FROZEN.__setitem__("Surasura.exe", {"app", "app.tls"}), "Surasura.exe holds app.tls and not certifi"),
    (lambda f: FROZEN.__setitem__("surasura-cli.exe", {"app", "app.tls"}), "surasura-cli.exe holds app.tls and not"),
    # Surasura's own licence files (GPL-3.0-or-later since 3.0): a program without one is not shared as its licence asks.
    (lambda f: (f / "LICENSE").unlink(), "own licence files"),
    (lambda f: (f / "LICENSE-EXCEPTION.md").unlink(), "own licence files"),
    (lambda f: (f / "licenses" / "Surasura-MIT-before-3.0.txt").unlink(), "own licence files"),
])
def test_each_damage_fails_its_check(tmp_path, damage, expected):
    folder, config = _program(tmp_path)
    damage(folder)
    failures, _facts = package_app.check_program(str(folder), config)
    assert any(expected in f for f in failures), failures


FREEZE_PATHS = []          # the PATH each stubbed freeze ran with, in order (`_stubbed_build`)


def _stubbed_build(tmp_path, monkeypatch, release, updater_builds=True, needs_installer=False, real_release=False,
                   **build_args):
    """build(release) with PyInstaller stubbed — each spec "builds" a tiny file where the real one would; the updater's
    fails when `updater_builds` is False — the SQLite swap stubbed, and the checks and the release's file list
    recording the program folder they read (`real_release`: the real `_build_release`). -> (the specs frozen, in
    order; {"checked" / "listed": the names seen, "release": the release's keyword arguments, "returned": what
    build() returned})."""
    import subprocess
    (tmp_path / "app").mkdir()
    with open(os.path.join(PROJECT, "app", "build_info.py"), "rb") as f:
        (tmp_path / "app" / "build_info.py").write_bytes(f.read())
    for name in package_app.OWN_LICENCE_FILES:              # the repo's licence files, which every download zip carries
        if not (tmp_path / name).exists():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_bytes(open(os.path.join(PROJECT, *name.split("/")), "rb").read())
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(package_app, "get_version", lambda: "3.0.0")
    monkeypatch.setattr(package_app, "_python_version", lambda: (3, 11, 4))
    frozen, seen = [], {}
    FREEZE_PATHS.clear()

    def pyinstaller(cmd, **kwargs):
        frozen.append(os.path.basename(cmd[-1]))
        FREEZE_PATHS.append((kwargs.get("env") or {}).get("PATH"))
        if frozen[-1] == "Surasura.spec":
            (tmp_path / "dist" / "Surasura" / "_internal").mkdir(parents=True)
            for exe in ("Surasura.exe", "surasura-cli.exe", "tsubasa.exe"):
                (tmp_path / "dist" / "Surasura" / exe).write_bytes(b"MZ")
        elif updater_builds:
            (tmp_path / "dist" / "updater.exe").write_bytes(b"MZ updater")
        return subprocess.CompletedProcess(cmd, 0 if updater_builds or frozen[-1] == "Surasura.spec" else 1)

    def checks(final, config):
        seen["checked"] = sorted(os.listdir(final))
        return [], {}
    monkeypatch.setattr(package_app.subprocess, "run", pyinstaller)
    monkeypatch.setattr(package_app, "swap_sqlite", lambda final, config: None)
    monkeypatch.setattr(package_app, "check_program", checks)
    if not real_release:
        monkeypatch.setattr(package_app, "_build_release",
                            lambda final, *a, **k: seen.update(release=k) or
                            seen.setdefault("listed", sorted(os.listdir(final))))
    monkeypatch.setattr(os, "startfile", lambda path: None, raising=False)
    seen["returned"] = package_app.build(release=release, skip_tests=True, needs_installer=needs_installer,
                                         **build_args)
    return frozen, seen


@pytest.mark.parametrize("release", [False, True])
def test_every_build_freezes_updater_exe_before_its_checks_and_its_file_list(tmp_path, monkeypatch, release):
    """updater.exe is the swapper a 3.x program's next update runs (S3.1 D9): every build freezes it — a test build
    too, not only --release — and puts it in the program before the checks, the zip, the installer and the release's
    parts list read the folder."""
    frozen, seen = _stubbed_build(tmp_path, monkeypatch, release)
    assert frozen == ["Surasura.spec", "updater.spec"]
    assert "updater.exe" in seen["checked"]
    assert ("updater.exe" in seen["listed"]) if release else ("listed" not in seen)


def test_a_build_whose_updater_exe_fails_stops_before_its_checks(tmp_path, monkeypatch, capsys):
    frozen, seen = _stubbed_build(tmp_path, monkeypatch, release=False, updater_builds=False)
    assert frozen == ["Surasura.spec", "updater.spec"] and seen == {"returned": False}
    assert "Build failed: every build needs updater.exe." in capsys.readouterr().out


@pytest.mark.parametrize("needs_installer", [False, True])
def test_a_build_stamps_its_install_shape_and_hands_the_override_to_its_release(tmp_path, monkeypatch,
                                                                               needs_installer):
    """The program carries the .iss's shape in its stamp — what its next update compares with the release's (S3.1
    D7) — and --needs-installer reaches the release's update.json as given."""
    _frozen, seen = _stubbed_build(tmp_path, monkeypatch, release=True, needs_installer=needs_installer)
    stamp = json.loads((tmp_path / "dist" / "Surasura" / "_internal" / "build_stamp.json").read_text(encoding="utf-8"))
    assert stamp["install_shape"] == package_app.install_shape()
    assert seen["release"]["needs_installer"] is needs_installer


def test_the_repo_holds_surasuras_own_licence_files_gpl_3_or_later_with_its_exception_and_the_old_mit_notice():
    """The licence switch (3.0, Sonic 2026-11-09): LICENSE is the GPL version 3's own text, LICENSE-EXCEPTION.md the
    written exception with Surasura's copyright line, and the MIT notice stays for the code released under it (2.5.x and
    before) — the files every build ships (OWN_LICENCE_FILES)."""
    texts = {n: open(os.path.join(PROJECT, *n.split("/")), encoding="utf-8").read()
             for n in package_app.OWN_LICENCE_FILES}
    gpl, exception, mit = texts["LICENSE"], texts["LICENSE-EXCEPTION.md"], texts["licenses/Surasura-MIT-before-3.0.txt"]
    assert gpl.lstrip().startswith("GNU GENERAL PUBLIC LICENSE") and "Version 3, 29 June 2007" in gpl
    assert "Copyright (C) 2026 SonicSandbox" in exception and "any later version" in " ".join(exception.split())
    assert "section 7" in exception and "DRAFT" not in exception
    assert "MIT License" in mit and "2.5.x" in mit


def test_a_build_puts_the_repos_license_at_the_top_byte_for_byte_in_the_app_part(tmp_path, monkeypatch):
    """Settings › App reads its licence line from the LICENSE beside the program (app/credits.py): the build's step 3
    copies the repo's LICENSE — and since 3.0 its exception and the MIT notice before it (licenses/) — to the top of
    the program folder as they are, before the checks read the folder, and the release sends them in the app part with
    README.md (left out, they would fall into runtime, "")."""
    texts = {}
    for name in package_app.OWN_LICENCE_FILES:
        with open(os.path.join(PROJECT, *name.split("/")), "rb") as f:
            texts[name] = f.read()
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(texts[name])
    _frozen, seen = _stubbed_build(tmp_path, monkeypatch, release=False)
    assert seen["returned"] is True and {"LICENSE", "LICENSE-EXCEPTION.md", "licenses"} <= set(seen["checked"])
    for name, text in texts.items():
        assert (tmp_path / "dist" / "Surasura" / name).read_bytes() == text, name
        assert package_app.part_of(name, package_app.load_build_config()["parts"]) == "app", name


def test_the_command_line_hands_needs_installer_to_the_build(monkeypatch):
    """--needs-installer (the release's manual override, S3.1 D7) reaches build(): package_app.py's __main__ block run
    in the module's namespace with build() recorded."""
    source = _source(os.path.join(PROJECT, "package_app.py"))
    block = compile(source[source.index('if __name__ == "__main__":'):], "package_app.py", "exec")
    for argv, expected in ((["--release"], False), (["--release", "--needs-installer"], True)):
        seen = {}
        monkeypatch.setattr(sys, "argv", ["package_app.py", *argv])
        with pytest.raises(SystemExit):
            exec(block, dict(vars(package_app), __name__="__main__", build=lambda **k: seen.update(k) or True))
        assert seen["release"] is True and seen["needs_installer"] is expected


@pytest.mark.parametrize("built, code", [(True, 0), (False, 1)])
def test_a_failed_build_exits_1_and_a_built_one_0(monkeypatch, built, code):
    """the workflow's step and any script that runs package_app.py read its exit code; a build that stopped
    ("Build failed", "Build aborted") exited 0 and the step went green."""
    source = _source(os.path.join(PROJECT, "package_app.py"))
    block = compile(source[source.index('if __name__ == "__main__":'):], "package_app.py", "exec")
    monkeypatch.setattr(sys, "argv", ["package_app.py", "--skip-tests"])
    with pytest.raises(SystemExit) as stop:
        exec(block, dict(vars(package_app), __name__="__main__", build=lambda **k: built))
    assert stop.value.code == code


@pytest.mark.parametrize("release", [False, True])
def test_build_returns_true_when_it_built(tmp_path, monkeypatch, release):
    _frozen, seen = _stubbed_build(tmp_path, monkeypatch, release)
    assert seen["returned"] is True


@pytest.mark.parametrize("folder", ["dist", "build"])
def test_a_tree_that_cant_be_removed_stops_the_build_before_freezing(tmp_path, monkeypatch, capsys, folder):
    """an earlier build's dist\\Surasura still open (its Surasura running, a window on it) can't be removed; kept
    silently, its files would ride into the new build's zip and parts. The build stops, naming the folder and why."""
    import shutil
    (tmp_path / folder / "Surasura").mkdir(parents=True)
    (tmp_path / folder / "Surasura" / "Surasura.exe").write_bytes(b"MZ an earlier build")
    real = shutil.rmtree

    def held(path, *a, **k):
        if os.path.basename(os.path.normpath(path)) == folder:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return real(path, *a, **k)
    monkeypatch.setattr(package_app.shutil, "rmtree", held)
    frozen, seen = _stubbed_build(tmp_path, monkeypatch, release=False)
    assert frozen == [] and seen == {"returned": False}
    out = capsys.readouterr().out
    assert f"Build aborted: {tmp_path / folder} can't be removed" in out and "being used by another process" in out
    assert (tmp_path / folder / "Surasura" / "Surasura.exe").read_bytes() == b"MZ an earlier build"


def _fail_zip(*a, **k):
    raise OSError(28, "No space left on device")


def test_a_release_whose_full_zip_fails_stops_before_its_update_json(tmp_path, monkeypatch, capsys):
    """a release goes out with its full zip; without it the build stops before the release's files."""
    monkeypatch.setattr(package_app.shutil, "make_archive", _fail_zip)
    _frozen, seen = _stubbed_build(tmp_path, monkeypatch, release=True)
    assert seen["returned"] is False and "release" not in seen
    out = capsys.readouterr().out
    assert "Build failed: a release needs its full zip." in out and "Zip Archive:" not in out


def test_a_test_builds_failed_zip_only_warns_and_names_no_zip(tmp_path, monkeypatch, capsys):
    # Without --release the zip is a convenience: the build goes on, but never points at a zip that wasn't made.
    monkeypatch.setattr(package_app.shutil, "make_archive", _fail_zip)
    _frozen, seen = _stubbed_build(tmp_path, monkeypatch, release=False, zip_output=True)
    assert seen["returned"] is True
    out = capsys.readouterr().out
    assert "Warning: Could not create zip archive" in out and "Zip Archive:" not in out


def test_a_made_zip_is_named_at_the_end(tmp_path, monkeypatch, capsys):
    _frozen, seen = _stubbed_build(tmp_path, monkeypatch, release=False, zip_output=True)
    assert seen["returned"] is True and (tmp_path / "dist" / "Surasura_v3.0.0.zip").is_file()
    assert f"Zip Archive: {tmp_path / 'dist' / 'Surasura_v3.0.0.zip'}" in capsys.readouterr().out


def test_a_release_with_an_unusable_signing_key_fails_and_writes_no_update_json(tmp_path, monkeypatch, capsys):
    """SURASURA_SIGNING_KEY_FILE names a key that can't be used (here a hex key cut short): the release named a
    key, so it must never go out unsigned — the build fails and writes no update.json, no part."""
    key = tmp_path / "keys" / "surasura.hex"
    key.parent.mkdir()
    key.write_bytes(b"0123456789abcdef0123456789abcdef")
    monkeypatch.setenv(package_app.SIGNING_KEY_ENV, str(key))
    _frozen, seen = _stubbed_build(tmp_path, monkeypatch, release=True, real_release=True)
    assert seen["returned"] is False
    assert not list((tmp_path / "dist").glob("update.json*")) and not list((tmp_path / "dist").glob("surasura_part_*"))
    out = capsys.readouterr().out
    assert "can't be used" in out and "Build failed" in out and "0123456789abcdef" not in out


def test_a_release_with_no_key_named_is_still_written_unsigned(tmp_path, monkeypatch, capsys):
    # Today's behaviour, kept: no key named at all (a test build's release) -> update.json without a signature, said
    # loudly; a 3.x install is only told of it.
    monkeypatch.delenv(package_app.SIGNING_KEY_ENV, raising=False)
    _frozen, seen = _stubbed_build(tmp_path, monkeypatch, release=True, real_release=True)
    assert seen["returned"] is True
    assert (tmp_path / "dist" / "update.json").is_file() and not (tmp_path / "dist" / "update.json.sig").exists()
    assert "NOT signed" in capsys.readouterr().out


def test_a_build_whose_iss_cant_be_read_stops_before_freezing(tmp_path, monkeypatch, capsys):
    def unreadable(path=None):
        raise FileNotFoundError("packaging/surasura.iss")
    monkeypatch.setattr(package_app, "install_shape", unreadable)
    frozen, seen = _stubbed_build(tmp_path, monkeypatch, release=True)
    assert frozen == [] and seen == {"returned": False}
    assert "Build aborted: packaging/surasura.iss can't be read" in capsys.readouterr().out


@pytest.mark.parametrize("exe", ["Surasura.exe", "surasura-cli.exe"])
def test_a_left_out_module_frozen_into_either_program_fails_the_check(tmp_path, exe):
    """Koe is left out (Sonic 2026-10-23): a build that still froze it into either Python program must fail, a
    sub-module alone too; the modules the config ships (Junban, the YouTube module) never do."""
    folder, config = _program(tmp_path)
    FROZEN[exe] = {"modules", "modules.junban", "modules.junban.reposition", "modules.youtube_downloader"}
    assert package_app.check_program(str(folder), config)[0] == []
    FROZEN[exe] |= {"modules.koe.tts"}
    failures, facts = package_app.check_program(str(folder), config)
    assert facts["left_out"] == ["koe", "reels", "immersion_architect"]
    assert [f for f in failures if "leaves out" in f] == [f"{exe} holds modules the build config leaves out: "
                                                           "['modules.koe.tts']"]


def test_a_module_named_like_a_left_out_one_is_not_mistaken_for_it(tmp_path):
    """`modules.koe` is a prefix of `modules.koe_extra`'s name, not its package: only the package and its children
    count."""
    folder, config = _program(tmp_path)
    FROZEN["Surasura.exe"] = {"modules.koe_extra", "modules.reelsfeed"}
    assert package_app.check_program(str(folder), config)[0] == []


def test_a_program_whose_archive_cant_be_read_fails_closed(tmp_path, monkeypatch):
    """No reading, no proof the left-out modules are absent: a failure, never a silent pass."""
    folder, config = _program(tmp_path)
    monkeypatch.setattr(package_app, "frozen_modules", lambda exe: None)
    failures, _facts = package_app.check_program(str(folder), config)
    assert sum("archive can't be read" in f for f in failures) == 2


def test_files_of_a_left_out_module_under_internal_fail_the_check(tmp_path):
    """A data file collected beside the code (_internal/modules/koe/…) is the module shipping too."""
    folder, config = _program(tmp_path)
    (folder / "_internal" / "modules" / "junban").mkdir(parents=True)
    (folder / "_internal" / "modules" / "junban" / "パターン.json").write_text("{}", encoding="utf-8")
    assert package_app.check_program(str(folder), config)[0] == []
    (folder / "_internal" / "modules" / "koe").mkdir(parents=True)
    (folder / "_internal" / "modules" / "koe" / "voices.json").write_text("{}", encoding="utf-8")
    failures, _facts = package_app.check_program(str(folder), config)
    assert len(failures) == 1 and "files of modules the build config leaves out" in failures[0] and "voices.json"         in failures[0]


def test_the_archive_reader_says_none_for_a_file_that_is_no_archive(tmp_path, monkeypatch):
    """The real reader (PyInstaller's): a stand-in program, an empty file and a missing one are no archive."""
    pytest.importorskip("PyInstaller.archive.readers")
    monkeypatch.setattr(package_app, "archive_modules", _REAL_ARCHIVE_MODULES)
    (tmp_path / "Surasura.exe").write_bytes(b"MZ")
    (tmp_path / "empty.exe").write_bytes(b"")
    for name in ("Surasura.exe", "empty.exe", "missing.exe"):
        assert _REAL_FROZEN_MODULES(str(tmp_path / name)) is None


def test_an_archive_naming_none_of_surasuras_modules_is_no_reading(monkeypatch):
    """A PyInstaller that renames or splits the PYZ leaves the reader nothing to read: an empty set would pass the
    left-out check unread, so a reading without Surasura's own `app` modules is None (the fail-closed failure)."""
    readers = pytest.importorskip("PyInstaller.archive.readers")

    class Archive:
        def __init__(self, exe):
            self.toc = {"PYZ-00.pyz": None, "base_library.zip": None} if "pyz" in exe else {"other.bin": None}

        def open_embedded_archive(self, entry):
            return type("Pyz", (), {"toc": {"json": None, "encodings": None}})()       # the stdlib alone

    monkeypatch.setattr(readers, "CArchiveReader", Archive)
    monkeypatch.setattr(package_app, "archive_modules", _REAL_ARCHIVE_MODULES)
    assert _REAL_FROZEN_MODULES("no archive.exe") is None
    assert _REAL_FROZEN_MODULES("pyz without app.exe") is None


def test_the_real_reader_reads_the_built_program_when_there_is_one(monkeypatch):
    """Against this copy's own build, when one is there: the reader finds Surasura's own modules in it."""
    pytest.importorskip("PyInstaller.archive.readers")
    monkeypatch.setattr(package_app, "archive_modules", _REAL_ARCHIVE_MODULES)
    exes = [os.path.join(PROJECT, "dist", "Surasura", n) for n in ("Surasura.exe", "surasura-cli.exe")]
    exes = [e for e in exes if os.path.isfile(e)]
    if not exes:
        pytest.skip("no dist/Surasura build in this copy")
    for exe in exes:
        names = _REAL_FROZEN_MODULES(exe)
        assert names and "app.analyzer" in names, exe


def test_an_empty_folder_of_a_left_out_module_under_internal_fails_the_check(tmp_path):
    """An empty _internal/modules/koe/ would be found as a namespace package (`find_spec`): Koe would look present."""
    folder, config = _program(tmp_path)
    (folder / "_internal" / "modules" / "koe").mkdir(parents=True)
    failures, _facts = package_app.check_program(str(folder), config)
    assert len(failures) == 1 and "leaves out" in failures[0] and "koe" in failures[0]


def test_missing_qt_licences_fail_the_folder_and_the_zip(tmp_path):
    # No step 3b: no INDEX.txt, so neither the folder nor its zip passes; gathered, both do.
    import shutil
    folder, config = _program(tmp_path, licences=False)
    failures, _ = package_app.check_program(str(folder), config)
    assert len(failures) == 1 and "_internal/licenses/INDEX.txt can't be read" in failures[0]
    shutil.make_archive(str(tmp_path / "Surasura_v3.0.0"), "zip", root_dir=str(tmp_path), base_dir="Surasura")
    assert package_app.check_zip_licences(str(tmp_path / "Surasura_v3.0.0.zip")) == [
        "Surasura_v3.0.0.zip holds no _internal/licenses/INDEX.txt"]
    assert package_app.gather_licences(str(folder)) == []
    assert package_app.check_program(str(folder), config)[0] == []
    shutil.make_archive(str(tmp_path / "Surasura_v3.0.0"), "zip", root_dir=str(tmp_path), base_dir="Surasura")
    assert package_app.check_zip_licences(str(tmp_path / "Surasura_v3.0.0.zip")) == []


def test_a_program_with_pyqt6_whose_index_lacks_qts_texts_fails_the_folder_and_the_zip(tmp_path):
    # PyQt6 (GPL-3.0) and Qt (LGPL-3.0) never ship without their texts, whatever else the index says: here an INDEX.txt
    # that names the two with no files (as if the build Python's wheels had come without theirs).
    import shutil
    folder, config = _program(tmp_path)
    index = folder / "_internal" / "licenses" / "INDEX.txt"
    rows = [" · ".join(line.split(" · ")[:3] + ["(none)"]) if line.startswith(("PyQt6 · ", "PyQt6-Qt6 · ")) else line
            for line in index.read_text(encoding="utf-8").splitlines()]
    index.write_text("\n".join(rows) + "\n", encoding="utf-8")
    failures, _ = package_app.check_program(str(folder), config)
    assert sorted(f for f in failures if "names no licence text of" in f) == [
        "_internal/licenses/INDEX.txt names no licence text of PyQt6",
        "_internal/licenses/INDEX.txt names no licence text of PyQt6-Qt6"]
    shutil.make_archive(str(tmp_path / "Surasura_v3.0.0"), "zip", root_dir=str(tmp_path), base_dir="Surasura")
    assert package_app.check_zip_licences(str(tmp_path / "Surasura_v3.0.0.zip")) == [
        "Surasura_v3.0.0.zip's _internal/licenses/INDEX.txt names no licence text of PyQt6",
        "Surasura_v3.0.0.zip's _internal/licenses/INDEX.txt names no licence text of PyQt6-Qt6"]


def test_a_download_zip_without_surasuras_own_licence_files_fails_its_check(tmp_path):
    # The zip is what a learner downloads: GPL-3.0-or-later asks that its text go with the program, so the zip's check
    # names each of Surasura's own licence files it lacks, PyQt6 or not.
    import shutil
    folder, _config = _program(tmp_path, qt=False)
    shutil.make_archive(str(tmp_path / "Surasura_v3.0.0"), "zip", root_dir=str(tmp_path), base_dir="Surasura")
    assert package_app.check_zip_licences(str(tmp_path / "Surasura_v3.0.0.zip")) == []
    (folder / "LICENSE-EXCEPTION.md").unlink()
    shutil.rmtree(folder / "licenses")
    shutil.make_archive(str(tmp_path / "Surasura_v3.0.0"), "zip", root_dir=str(tmp_path), base_dir="Surasura")
    assert package_app.check_zip_licences(str(tmp_path / "Surasura_v3.0.0.zip")) == [
        "Surasura_v3.0.0.zip holds no LICENSE-EXCEPTION.md", "Surasura_v3.0.0.zip holds no licenses/Surasura-MIT-before-3.0.txt"]


def test_a_program_without_qt_needs_no_qt_licences(tmp_path):
    folder, config = _program(tmp_path, qt=False)
    assert package_app.check_program(str(folder), config)[0] == []


def test_every_document_a_build_puts_at_the_top_is_owned_by_the_updater(tmp_path):
    """U-S2 / IK-8: a one-click update moves only app.updater.OWNED_ENTRIES (and what the new release names), so the
    documents the build copies to the top (README.md, UPDATE_INSTRUCTIONS.md, RELEASE_NOTES.md, LICENSE) must be
    owned: else the update after the one that stops shipping one would leave it behind."""
    folder, config = _program(tmp_path)
    for name in ("README.md", "UPDATE_INSTRUCTIONS.md", "RELEASE_NOTES.md", "LICENSE"):
        (folder / name).write_text("# すらすら 3.0\n", encoding="utf-8")
    failures, _facts = package_app.check_program(str(folder), config)
    assert failures == []
    (folder / "NOTES.md").write_text("# 語彙\n", encoding="utf-8")
    failures, _facts = package_app.check_program(str(folder), config)
    assert [f for f in failures if "OWNED_ENTRIES" in f and "NOTES.md" in f] == failures


def test_the_build_stamp_is_canonical_json(tmp_path):
    (tmp_path / "_internal").mkdir()
    path = package_app.write_build_stamp(str(tmp_path), "3.0.0", "id-1", "Surasura-test", "fedcba9876543210")
    data = open(path, "rb").read()
    assert data == package_app.canonical_json(json.loads(data))
    assert json.loads(data)["data_name"] == "Surasura-test"
    assert json.loads(data)["install_shape"] == "fedcba9876543210"


@pytest.mark.parametrize("name, ok", [("Surasura", True), ("Surasura-test", True), ("Surasura_2", True),
                                      ("", False), ("a/b", False), ("..", False), ("テスト", False), (None, False)])
def test_a_data_name_is_a_plain_folder_name(name, ok):
    assert package_app.valid_data_name(name) is ok


@pytest.mark.parametrize("name", ["surasura", "SURASURA", "SuraSura"])
def test_the_real_name_in_another_case_is_refused_wherever_the_real_name_gates(tmp_path, name):
    """Windows' folders ignore case, so `--data-name surasura` would install into the real
    %LOCALAPPDATA%\\Programs\\Surasura and write the real Houseki\\Surasura\\library.json, its uninstall would remove
    the real program's files, and its mutex (case-sensitive) wouldn't be the real one's."""
    assert package_app.valid_data_name(name)                          # a plain folder name on its own ...
    assert not package_app.valid_data_name(name, "Surasura")          # ... but the real install's folders
    assert package_app.valid_data_name("Surasura", "Surasura") and package_app.valid_data_name("Surasura-test",
                                                                                                "Surasura")
    with pytest.raises(ValueError):
        package_app.installer_defines("3.0.0", name, str(tmp_path), "Surasura")


def test_a_build_named_the_real_name_in_another_case_stops_before_freezing(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(package_app, "get_version", lambda: "3.0.0")
    monkeypatch.setattr(package_app.subprocess, "run", lambda *a, **k: pytest.fail("nothing is frozen"))
    assert package_app.build(skip_tests=True, data_name="surasura") is False
    assert "in another case" in capsys.readouterr().out


def test_default_lists_go_to_internal_defaults_never_a_library(tmp_path, monkeypatch):
    """The bundled lists leave the program folder's User Files\\ (D15) for _internal\\defaults\\<lang>\\."""
    for lang, names in package_app.DEFAULT_LISTS.items():
        (tmp_path / "User Files" / lang).mkdir(parents=True)
        for name in names:
            (tmp_path / "User Files" / lang / name).write_text("食べる,1\n" if lang == "ja" else "吃,1\n",
                                                                encoding="utf-8")
    (tmp_path / "User Files" / "jiten_freq_Anime.zip").write_bytes(b"PK")
    final = tmp_path / "dist" / "Surasura"
    (final / "_internal").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    written = package_app.copy_default_lists(str(final))
    assert "_internal/defaults/ja/frequency_list_ja_global50k.csv" in written
    assert "_internal/defaults/ja/jiten_freq_Anime.zip" in written
    assert "_internal/defaults/zh/IgnoreList.txt" in written
    assert not (final / "User Files").exists()


def test_the_bundled_ignore_list_carries_the_trees_blacklist_and_no_blacklist_is_bundled(tmp_path, monkeypatch):
    """Kotoba-WS2 (one Ignore list): a new library starts with the default Blacklist's words on its Ignore list, and no
    Blacklist.txt a library missing it would be given again at every start (and merged again)."""
    ja = tmp_path / "User Files" / "ja"
    ja.mkdir(parents=True)
    (ja / "IgnoreList.txt").write_bytes("﻿# Add words to ignore here (one per line)\n彼の\n一人\n".encode("utf-8"))
    (ja / "Blacklist.txt").write_bytes("﻿# ja Blacklist\n一人\n為る\nそう-様態5\n".encode("utf-8"))
    final = tmp_path / "dist" / "Surasura"
    (final / "_internal").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    written = package_app.copy_default_lists(str(final))
    assert "_internal/defaults/ja/IgnoreList.txt" in written
    assert not any(path.endswith("Blacklist.txt") for path in written)
    lines = (final / "_internal" / "defaults" / "ja" / "IgnoreList.txt").read_text(encoding="utf-8-sig").splitlines()
    assert lines[:3] == ["# Add words to ignore here (one per line)", "彼の", "一人"]
    assert lines[3].startswith("# from Blacklist.txt") and lines[4:] == ["為る", "そう-様態5"]
    assert (ja / "Blacklist.txt").exists()                  # the tree's own list is only read


# --- the install shape (S3.1 D7): what only the installer can change ------------------------------------------------------

ISS = os.path.join(PROJECT, "packaging", "surasura.iss")
FILES_LINE = 'Source: "{#ProgramDir}\\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs\n'


def _shape(tmp_path, text, raw=None):
    path = tmp_path / "variant.iss"
    path.write_bytes(raw if raw is not None else text.encode("utf-8"))
    return package_app.install_shape(str(path))


def _edit(text, old, new):
    assert text.count(old) == 1, old          # a guard on the guard: the edit lands where it says
    return text.replace(old, new)


# Installs since 3.0.28 carry this shape: a build with another is an installer update for every one of them (the
# setup's window instead of the quick in-app update, and no preview goes in by itself). One changed word in the .iss is
# enough. Change it here only when the installer really has to run on every learner's PC.
RELEASED_SHAPE = "6ff0aec86a41ab14"


def test_the_installer_is_still_the_released_one():
    assert package_app.install_shape() == RELEASED_SHAPE, \
        "packaging/surasura.iss changed: every installed Surasura would need the setup's window for this update"


def test_the_install_shape_is_16_hex_of_the_shipped_iss():
    shape = package_app.install_shape()
    assert len(shape) == 16 and all(c in "0123456789abcdef" for c in shape)
    assert package_app.install_shape(ISS) == shape


@pytest.mark.parametrize("change", [
    lambda t: t.replace("\n", "\r\n"),                                                   # a checkout's CRLF
    lambda t: _edit(t, "[Setup]\n", "\n\n[Setup]\n\n"),                                  # blank lines
    lambda t: _edit(t, "[Setup]\n", "[Setup]\n; 新しい説明: a comment\n"),                 # a ; comment
    lambda t: _edit(t, "PrivilegesRequired=lowest\n", "  PrivilegesRequired=lowest   \n"),   # outer spaces
    lambda t: _edit(t, "[Code]\n", "[Code]\n// a Pascal comment\n"),
    lambda t: _edit(t, "{ The library named in library.json, for the uninstaller's last message ('' when it can't "
                       "be read). }", "{ The library library.json names (reworded). }"),        # a { } comment line
    lambda t: _edit(t, FILES_LINE, FILES_LINE.replace("ignoreversion ", "ignoreversion restartreplace ")),
    lambda t: _edit(t, FILES_LINE, FILES_LINE + 'Source: "extra.dll"; DestDir: "{app}"\n'),
    lambda t: _edit(t, "[Files]\n", "[FILES]\n"),                                        # Inno's sections: any case
], ids=["CRLF", "blank lines", "; comment", "outer spaces", "// comment", "{ } comment", "a [Files] flag",
        "a [Files] line", "[FILES]"])
def test_comments_spacing_line_ends_and_files_never_move_the_shape(tmp_path, change):
    text = open(ISS, encoding="utf-8").read()
    assert _shape(tmp_path, change(text)) == package_app.install_shape(ISS)


def test_a_byte_order_mark_never_moves_the_shape(tmp_path):
    with open(ISS, "rb") as f:
        assert _shape(tmp_path, "", raw=b"\xef\xbb\xbf" + f.read()) == package_app.install_shape(ISS)


@pytest.mark.parametrize("change", [
    lambda t: _edit(t, "AppPublisher=SonicSandbox\n", "AppPublisher=Houseki\n"),
    lambda t: _edit(t, '[Icons]\nName: "{autoprograms}\\{#AppName}"', '[Icons]\nName: "{userdesktop}\\{#AppName}"'),
    lambda t: _edit(t, 'Type: files; Name: "{app}\\RELEASE_NOTES.md"\n',
                    'Type: files; Name: "{app}\\RELEASE_NOTES.md"\nType: files; Name: "{app}\\NOTES.md"\n'),
    lambda t: _edit(t, "  Result := Trim(ExpandConstant('{param:LIBRARY|}'));",
                    "  Result := ExpandConstant('{param:LIBRARY|}');"),
    lambda t: _edit(t, "[Code]\n", "[Code]\n{$DEFINE TRACE}\n"),                         # a directive, not a comment
    lambda t: _edit(t, "  NoteFailed: Boolean;\n", "  NoteFailed: Boolean;\n  { a } Spare: Boolean; { b }\n"),
    lambda t: _edit(t, FILES_LINE, FILES_LINE + '\n[InstallDelete]\nType: files; Name: "{app}\\old.dll"\n'),
], ids=["[Setup]", "[Icons]", "[UninstallDelete]", "[Code]", "{$ directive", "code between { }",
        "a section after [Files]"])
def test_what_only_the_installer_can_change_moves_the_shape(tmp_path, change):
    text = open(ISS, encoding="utf-8").read()
    assert _shape(tmp_path, change(text)) != package_app.install_shape(ISS)


# --- the package proof's paths and the merge gate that waits for it (D19) -------------------------------------------------

PACKAGE_YML = os.path.join(PROJECT, ".github", "workflows", "package.yml")
PR_MERGE_YML = os.path.join(PROJECT, ".github", "workflows", "pr-merge.yml")


def _package_paths():
    """package.yml's `on.pull_request.paths`, in order."""
    lines = _source(PACKAGE_YML).splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "paths:")
    paths = []
    for line in lines[start + 1:]:
        if not line.strip().startswith('- "'):
            break
        paths.append(line.strip()[3:-1])
    return paths


def _proof_paths():
    """pr-merge.yml's PROOF_PATHS (a folded scalar: its lines joined by spaces), as words."""
    lines = _source(PR_MERGE_YML).splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "PROOF_PATHS: >-")
    indent = len(lines[start]) - len(lines[start].lstrip())
    words = []
    for line in lines[start + 1:]:
        if not line.strip() or len(line) - len(line.lstrip()) <= indent:
            break
        words += line.split()
    return words


def test_the_package_proof_runs_on_everything_it_proves():
    # Review P item 6: a pull request changing the command line, the stamp's module, the smoke script or the workflows
    # themselves never started the proof, and the merge gate then found no run and passed.
    paths = _package_paths()
    for path in ("packaging/**", "package_app.py", "updater_helper.py", "app/updater.py", "app/update_checker.py",
                 "app_entry.py", "app/build_info.py", "app/cli/**", "scripts/cli_smoke.py",
                 ".github/workflows/package.yml", ".github/workflows/pr-merge.yml",
                 "requirements.txt"):      # T1 B: a tsubasa pin bump alone is proved frozen too
        assert path in paths, path


def test_the_merge_gate_knows_the_same_paths_as_the_proof():
    """GitHub can't share one list between a workflow's `paths` and another's shell, so the list is written twice:
    pr-merge.yml's PROOF_PATHS must be package.yml's `paths`, the same strings in the same order."""
    assert _proof_paths() == _package_paths()


def _git_bash():
    """Git for Windows' bash (never WSL's, which `bash` on PATH may be), or /bin/bash elsewhere; None when missing."""
    import shutil
    if sys.platform != "win32":
        return shutil.which("bash")
    git = shutil.which("git")
    places = [os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Git")]
    if git:
        places = [os.path.dirname(os.path.dirname(git)), os.path.dirname(os.path.dirname(os.path.dirname(git)))] + places
    for root in places:
        for rel in (("usr", "bin", "bash.exe"), ("bin", "bash.exe")):
            if os.path.isfile(os.path.join(root, *rel)):
                return os.path.join(root, *rel)
    return None


def _merge_script():
    """The merge step's `run: |` block, dedented."""
    lines = _source(PR_MERGE_YML).splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "run: |")
    indent = len(lines[start]) - len(lines[start].lstrip()) + 2
    block = []
    for line in lines[start + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) < indent:
            break
        block.append(line[indent:])
    script = "\n".join(block) + "\n"
    assert "${{" not in script                     # all it reads comes through the step's env
    return script


# `gh` as the merge step meets it, answering from FAKE_* (what --jq would have printed) and logging every call: a shell
# function, so no real gh (and no network) is ever reached.
FAKE_GH = r'''
gh() {
  echo "gh $*" >> "$GH_LOG"
  case "$*" in
    "pr view"*) echo "$FAKE_BASE abc123 false true";;
    *workflows/pr.yml/runs*) echo "11 completed success";;
    *actions/runs/11/jobs*) echo "success";;
    *"actions/runs?"*) echo "$FAKE_PROOF";;
    *contents/.github/workflows/package.yml*)
      if [ "$FAKE_YML" = error ]; then echo "gh: Bad Gateway (HTTP 502)" >&2; return 1; fi
      for ref in $FAKE_YML; do
        case "$*" in *"ref=$ref "*) echo ".github/workflows/package.yml"; return 0;; esac
      done
      echo "gh: Not Found (HTTP 404)" >&2; return 1;;
    *pulls/7/files*) if [ "$FAKE_FILES" = error ]; then return 1; fi; printf '%s\n' "$FAKE_FILES";;
    "pr merge"*|"pr edit"*) ;;
    *) echo "unexpected: gh $*" >&2; return 9;;
  esac
}
'''

BASH = _git_bash()


@pytest.mark.skipif(not BASH, reason="no bash on this PC")
@pytest.mark.parametrize("proof, files, yml, base, merged", [
    # No run on the head and the pull request touches the proof's paths: it hasn't started yet -> refused.
    ("none - -", "packaging/surasura.iss", "abc123 3.0-dev", "3.0-dev", False),
    ("none - -", "docs/a b.md\napp/cli/contract.py", "abc123 3.0-dev", "3.0-dev", False),
    ("none - -", ".github/workflows/pr-merge.yml", "3.0-dev", "3.0-dev", False),     # the head predates package.yml
    # Nothing of the proof's touched (a name that only starts like one is not one of them) -> merged.
    ("none - -", "docs/すらすら.md\npackaging_notes.md\napp/updater.py.orig", "abc123 3.0-dev", "3.0-dev", True),
    # 2.x-dev has no package.yml at all: nothing would ever run, so nothing is waited for.
    ("none - -", "packaging/Surasura.spec", "", "2.x-dev", True),
    # A run on the head: it decides, whatever is touched.
    ("22 completed success", "packaging/surasura.iss", "abc123 3.0-dev", "3.0-dev", True),
    ("22 in_progress -", "docs/x.md", "abc123 3.0-dev", "3.0-dev", False),
    # A question the gate can't answer refuses.
    ("none - -", "error", "abc123 3.0-dev", "3.0-dev", False),
    ("none - -", "package_app.py", "error", "3.0-dev", False),
], ids=["touched", "touched among others", "base has it", "untouched", "2.x-dev", "passed", "running",
        "files unreadable", "package.yml lookup fails"])
def test_the_merge_gate_waits_for_a_proof_that_has_not_started(tmp_path, proof, files, yml, base, merged):
    """Review P item 7: "no package proof run" passed as "nothing to prove" even when the pull request touched the
    proof's paths and its run simply wasn't listed yet. The merge step's own shell runs here (bash -e, as Actions runs
    it) with `gh` answering as GitHub would after --jq: merged = `gh pr merge` called; refused = the label taken off,
    exit 1. The jq filters themselves are not run (GitHub's answers are stood in for)."""
    import subprocess
    script = tmp_path / "merge.sh"
    script.write_text(FAKE_GH + _merge_script(), encoding="utf-8", newline="\n")
    log = tmp_path / "gh.log"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GH_", "GITHUB_"))}
    env.update(GH_LOG=str(log).replace("\\", "/"), PR="7", REPO="example/surasura", LABELLED="abc123",
               PROOF_PATHS=" ".join(_proof_paths()), FAKE_PROOF=proof, FAKE_FILES=files, FAKE_YML=yml,
               FAKE_BASE=base)
    proc = subprocess.run([BASH, "-e", str(script).replace("\\", "/")], env=env, capture_output=True, timeout=60)
    calls = log.read_text(encoding="utf-8") if log.exists() else ""
    output = proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")
    assert "unexpected" not in output, output
    if merged:
        assert proc.returncode == 0 and "gh pr merge 7" in calls and "--remove-label" not in calls, output
    else:
        assert proc.returncode == 1 and "gh pr merge" not in calls and "--remove-label reviewed" in calls, output
    if (proof, merged) == ("none - -", False) and "error" not in (files, yml):
        assert "the package proof hasn't started yet" in output
