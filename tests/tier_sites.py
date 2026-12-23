"""Every place the app starts work off the press — a thread, a pool, a timer, a child process — found in the source
(AST, never imported), for the interaction hierarchy's guard (`tests/test_tiers_declared.py`) and the strict run's
reconciler (`tests/conftest.py`). HIER-DECLARE, K3; TheForge 3.0 tracks/window/work/timing-inspector/SPEC.md § 1.1.

A **site** is one start, named so that an unrelated edit leaves it alone and a second start in the same function is
seen (ARCH-ADVERSARY-3 M8): (file, the function it sits in — dotted, `<module>` at the top —, its kind, what it calls,
its target). Line numbers are never part of it. The target is the work handed over when it is a name (`self._run`,
`_body`); `<lambda>` / `<call>` / `<expr>` otherwise; "" for a start that hands over no function (a child, a pool's
making). Two equal sites in one function are counted: the listings hold (site, count).

Kinds: `thread` (threading's Thread or Timer, or a class of Thread's), `pool` (an executor, a multiprocessing pool, Qt's
thread pool, the window's `run_in_worker`), `timer` (a QTimer made, or a single shot), `child` (subprocess's starts,
os.startfile / os.system, and the starts that wrap them: `tools.run`, Anki Miner's `_popen`). Names are followed
through `import … as` and `from … import … as`. `power.popen_below_normal` / `popen_idle` are children declared T2 by
their start (SPEC § 1.1); `window_idle.thread`, `Worker` and `run_in_worker` with `tier=` are declared by their call:
all are found as `declared`, never listed.
"""
import ast
import collections
import hashlib
import os
import re

import bisect

from tests.flake_lints import _parse, _statements, _text

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The app and the public modules. A private module in the checkout: `private_modules`, its rows beside its own tests.
SCANNED = ("app", "modules/junban", "modules/ukai", "modules/youtube_downloader", "app_entry.py")

THREADS = {"threading.Thread", "threading.Timer"}
POOLS = {"concurrent.futures.ThreadPoolExecutor", "concurrent.futures.ProcessPoolExecutor",
         "concurrent.futures.thread.ThreadPoolExecutor", "concurrent.futures.process.ProcessPoolExecutor",
         "multiprocessing.Pool", "multiprocessing.pool.Pool", "multiprocessing.pool.ThreadPool",
         "PyQt6.QtCore.QThreadPool"}
POOL_ATTRS = {"Pool", "ThreadPool", "ThreadPoolExecutor", "ProcessPoolExecutor"}   # a context's: `ctx.Pool(…)`
TIMERS = {"PyQt6.QtCore.QTimer", "PyQt6.QtCore.QTimer.singleShot"}
CHILDREN = {"subprocess.Popen", "subprocess.run", "subprocess.call", "subprocess.check_call",
            "subprocess.check_output", "os.startfile", "os.system"}
# Starts that wrap one of the above for their callers: each caller is a site of its own (M8's wrapper callers).
WRAPPER_CALLS = {"run_in_worker": "pool", "_popen": "child"}
WRAPPER_MODULE_CALLS = {"tools.run": "child"}        # `tools.run(registry, kind, …)`: a tool's child, as a gated job
# Declared by the start itself (never listed): a child's class is fixed at its launch, a thread's tier is its call's.
DECLARED_CALLS = {"popen_below_normal": "child", "popen_idle": "child"}
DECLARED_THREAD = "thread"                           # `window_idle.thread(target, name=…, tier=…)`
QUEUE = "app.services.automation.Worker"             # a service's queue: declared by `tier=` at its making (D5)


# A file that names none of these starts nothing: it is never parsed (two thirds of the files).
_MAY_START = re.compile(r"Thread|Timer|Pool|Executor|singleShot|subprocess|startfile|os\.system|run_in_worker|_popen"
                        r"|tools\.run|popen_|window_idle|Worker")


def private_modules(root=ROOT):
    """The modules in this checkout the public repo doesn't hold ("modules/<name>"; a left-over folder with no code:
    none). GitHub has none. Read by `tests/test_tiers_private.py`."""
    top = os.path.join(root, "modules")
    names = sorted(os.listdir(top)) if os.path.isdir(top) else ()
    return [f"modules/{n}" for n in names if f"modules/{n}" not in SCANNED and files(root, (f"modules/{n}",))]


def mark(site, i):
    """The i-th such call at `site`, as `tests/tiers_frozen.py` keeps it."""
    return hashlib.sha256(repr((*site, i)).encode("utf-8")).hexdigest()[:8]


def files(root=ROOT, tops=SCANNED):
    """The .py files under `tops`, as "/" paths from the top, sorted (tests/ and __pycache__ left out)."""
    out = []
    for top in tops:
        full = os.path.join(root, top)
        if os.path.isfile(full):
            out.append(top)
            continue
        for folder, dirs, names in os.walk(full):
            dirs[:] = sorted(d for d in dirs if d not in ("tests", "__pycache__"))
            out += [os.path.relpath(os.path.join(folder, n), root).replace(os.sep, "/") for n in names
                    if n.endswith(".py")]
    return sorted(out)


def _aliases(tree):
    """{a name bound by an import: the dotted name it stands for} — `import a.b as c`, `from a import b as c`."""
    out = {}
    for node in _statements(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                out[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for a in node.names:
                out[a.asname or a.name] = f"{node.module}.{a.name}"
        elif isinstance(node, ast.ImportFrom) and node.level:
            for a in node.names:                    # (a relative import: its last part is what the scan matches on)
                out[a.asname or a.name] = f"{node.module or ''}.{a.name}".lstrip(".")
    return out


def _dotted(node, aliases):
    """The dotted name a call's function stands for, through the imports, else None (a call on a call's value)."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    head = aliases.get(node.id, node.id)
    return ".".join([head, *reversed(parts)])


def _target(node):
    if node is None:
        return ""
    if isinstance(node, (ast.Name, ast.Attribute)):
        return ast.unparse(node)
    if isinstance(node, ast.Lambda):
        return "<lambda>"
    if isinstance(node, ast.Call):
        return "<call>"
    return "<expr>"


def _tier_name(node):
    """The tier a declaration names — "T0" / "T1" / "T2" for `T1`, `window_idle.T1`; its text otherwise (`T1 if … else
    T2` names none): the declared row's last part (`TIER1` lists the T1 ones)."""
    text = ast.unparse(node) if node is not None else ""
    last = text.rsplit(".", 1)[-1]
    return last if last in ("T0", "T1", "T2") and isinstance(node, (ast.Name, ast.Attribute)) else text


def _kw(call, name):
    return next((k.value for k in call.keywords if k.arg == name), None)


def _says_tier(call):
    """The call names a tier (`tier=None`, or none at all: it declares nothing)."""
    tier = _kw(call, "tier")
    return tier is not None and not (isinstance(tier, ast.Constant) and tier.value is None)


def _classify(call, aliases):
    """(kind, callee, target) of a call that starts work, or ("declared", …) for one declared by its start, else None."""
    f = call.func
    dotted = _dotted(f, aliases)
    last = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None
    if isinstance(f, ast.Name) and dotted and dotted != last:
        last = dotted.rsplit(".", 1)[-1]            # (`from … import run_in_worker as rw`: its own name)
    if dotted in THREADS:
        target = _kw(call, "target") if dotted.endswith("Thread") else \
            (call.args[1] if len(call.args) > 1 else _kw(call, "function"))
        return "thread", dotted, _target(target)
    if dotted in POOLS or (isinstance(f, ast.Attribute) and last in POOL_ATTRS):
        return "pool", dotted or f"<…>.{last}", ""
    if isinstance(f, ast.Attribute) and last == "start" and "QThreadPool" in ast.unparse(f.value):
        return "pool", "QThreadPool.start", _target(call.args[0] if call.args else None)
    if dotted in TIMERS or (isinstance(f, ast.Attribute) and last == "singleShot"):
        slot = call.args[-1] if dotted != "PyQt6.QtCore.QTimer" and call.args else None
        return "timer", "QTimer.singleShot" if last == "singleShot" else "QTimer", _target(slot)
    if dotted in CHILDREN:
        return "child", dotted, ""
    if dotted == QUEUE or (dotted == "Worker" and isinstance(f, ast.Name)):
        return ("declared" if _says_tier(call) else "queue"), "Worker", ""
    if last in DECLARED_CALLS:
        return "declared", last, ""
    if isinstance(f, ast.Attribute) and last == DECLARED_THREAD and dotted and dotted.endswith("window_idle.thread"):
        return "declared", "window_idle.thread", _target(call.args[0] if call.args else _kw(call, "target"))
    if last in WRAPPER_CALLS and (isinstance(f, ast.Name) or (dotted or "").endswith(f"bridge.{last}")
                                  or last == "_popen"):
        declared = last == "run_in_worker" and _says_tier(call) and _kw(call, "pressed") is None   # (`press.run`'s)
        kind = "declared" if declared else WRAPPER_CALLS[last]
        return kind, last, _target(call.args[0] if call.args and last == "run_in_worker" else None)
    if dotted and any(dotted == w or dotted.endswith("." + w) for w in WRAPPER_MODULE_CALLS):
        return "child", "tools.run", ""
    return None


_START_MODULES = re.compile(r"^(threading|subprocess|concurrent|multiprocessing)\b|QTimer|QThreadPool")


def scan(rel, root=ROOT):
    """(sites: Counter of (file, function, kind, callee, target), declared: Counter of the same) in `rel`."""
    found, declared = collections.Counter(), collections.Counter()
    text = _text(root, rel)
    if not _MAY_START.search(text):
        return found, declared
    tree = _parse(root, rel)
    aliases = _aliases(tree)
    # A statement whose lines name no start (nor a name an import bound to one: `T` for `Thread as T`) holds none:
    # its subtree is skipped — one prefix-sum look a statement (the walk of every node took 5 s, this 1).
    local = sorted(n for n, v in aliases.items() if (_START_MODULES.search(v) or _MAY_START.search(v.rsplit(".", 1)[-1]))
                   and not _MAY_START.search(n))
    may = re.compile(_MAY_START.pattern + "".join(rf"|\b{re.escape(n)}\b" for n in local))
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    hit = [0] * (len(starts) + 1)
    for m in may.finditer(text):
        hit[bisect.bisect_right(starts, m.start())] = 1
    hits = [0]
    for h in hit[1:]:
        hits.append(hits[-1] + h)

    def visit(node, owner):
        for child in ast.iter_child_nodes(node):
            first = min([child.lineno, *(d.lineno for d in getattr(child, "decorator_list", ()))]) \
                if isinstance(child, ast.stmt) else 0
            if isinstance(child, ast.stmt) and not hits[child.end_lineno] - hits[first - 1]:
                continue
            name = owner
            if isinstance(child, ast.ClassDef):
                name = f"{owner}.{child.name}" if owner != "<module>" else child.name
                if any(_dotted(b, aliases) == "threading.Thread" for b in child.bases):
                    found[(rel, name, "thread", "class(threading.Thread)", "")] += 1
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = f"{owner}.{child.name}" if owner != "<module>" else child.name
            elif isinstance(child, ast.Call):
                got = _classify(child, aliases)
                if got is not None:
                    kind, callee, target = got
                    if kind == "declared" and callee == "window_idle.thread" and not _says_tier(child):
                        kind = "thread"            # (a thread call that names no tier declares nothing)
                    if kind == "declared":
                        real = DECLARED_CALLS.get(callee, {"Worker": "queue", "run_in_worker": "pool"}.get(callee, "thread"))
                        named = "T2" if callee in DECLARED_CALLS else _tier_name(_kw(child, "tier"))
                        declared[(rel, owner, real, callee, f"{target}|{named}")] += 1
                    else:
                        found[(rel, owner, kind, callee, target)] += 1
            visit(child, name)
    visit(tree, "<module>")
    return found, declared


def every_site(root=ROOT, tops=SCANNED):
    """(listed-or-not starts, declared starts) across every file under `tops`: two Counters of sites."""
    found, declared = collections.Counter(), collections.Counter()
    for rel in files(root, tops):
        f, d = scan(rel, root)
        found.update(f)
        declared.update(d)
    return found, declared
