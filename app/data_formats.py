"""The formats of what Surasura keeps on disk, by number (BETA-CHANNEL, 2026-12-18): the beta channel's rule.

**A beta never changes data that stable can't read**. Each number in `STAMPS` names the format one
piece writes; a newer program that moves a number writes what an older one can't use:
- "data": an older Surasura can't write it (the library store opens read-only, "made by a newer Surasura"; Connect's
  ledger refuses it): a beta that moves one says so before *Update now* (`services.updates.body`), and ↩ Back is not
  offered after it (`update_snapshot`);
- "cache": an older Surasura reads it again once (the word store rebuilds, the list is made again): ↩ Back costs one
  re-read, nothing is lost.

Read two ways, one table: `current()` — this program's own numbers (a frozen build's from `build_info.DATA_FORMATS`,
which the freeze writes; from source, its own files read by `from_source`) — and `from_source(read)`, the numbers in
a tree's source files as text (`ast`, never an import), for the build's update.json (`package_app._build_release`) and
the beta cut's guard (`packaging/beta_cut.py`: the beta's tree against the last stable tag's). A number added to the
code goes in `STAMPS` too (`tests/test_data_formats.py` fails for one it can't find).

Light: the standard library only."""
import ast
import os

DATA, CACHE = "data", "cache"

# name -> (file from the repo's top folder, the module-level name assigned an int there, kind)
STAMPS = {
    "library_store": ("app/library_store.py", "STORE_SCHEMA", DATA),
    "library_copy": ("app/library_store.py", "COPY_FORMAT", DATA),
    "connect_ledger": ("app/connect/ledger.py", "SCHEMA", DATA),
    "word_store": ("app/token_index.py", "SCHEMA_VERSION", CACHE),
    "engine": ("app/analyzer.py", "ENGINE_REVISION", CACHE),
}

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def number_in(text, name):
    """The int `name` is assigned at the top level of the Python source `text` (its last plain assignment), or None."""
    found = None
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            value = node.value
            if isinstance(value, ast.Constant) and isinstance(value.value, int) and not isinstance(value.value, bool):
                found = value.value
    return found


def from_source(read):
    """{name: int} from a tree's source: `read(path)` gives a file's text (path from the repo's top folder), or None
    when the tree has no such file. A number the file doesn't assign as a plain int is left out."""
    cache, out = {}, {}
    for name, (path, attr, _kind) in STAMPS.items():
        if path not in cache:
            cache[path] = read(path)
        text = cache[path]
        value = number_in(text, attr) if text else None
        if value is not None:
            out[name] = value
    return out


def _read_here(path):
    try:
        with open(os.path.join(_ROOT, *path.split("/")), "r", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


_HERE = []      # this program's own numbers from its source files, read once: they never change while it runs


def current():
    """This program's own numbers: the freeze's (`build_info.DATA_FORMATS`), else its source files' — read once a
    process. Why once: the update sheet asks on every state of a test version's offer (`services.updates.body`, under
    the service's lock), and each read parses ~35,000 lines (0.6 s here, over 1 s on GitHub's runner), so the window's
    `state()` waited seconds a tick (AB-VOLUMES s2, core 2/8 red twice, 2026-12-19)."""
    from app import build_info
    frozen = getattr(build_info, "DATA_FORMATS", None)
    if isinstance(frozen, dict) and frozen:
        return dict(frozen)
    if not _HERE:
        _HERE.append(from_source(_read_here))
    return dict(_HERE[0])


def moved(newer, older, kind=DATA):
    """The names of `kind` whose number in `newer` is above `older`'s -> a sorted list of (name, older, newer). A name
    either side lacks is never counted (an older release that carried none says nothing)."""
    out = []
    for name, (_path, _attr, k) in STAMPS.items():
        if k != kind or not isinstance(newer, dict) or not isinstance(older, dict):
            continue
        a, b = older.get(name), newer.get(name)
        if isinstance(a, int) and isinstance(b, int) and not isinstance(a, bool) and not isinstance(b, bool) and b > a:
            out.append((name, a, b))
    return sorted(out)
