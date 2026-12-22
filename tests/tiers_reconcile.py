"""The strict run's own count of thread starts, beside the ledger (HIER-DECLARE, K3; SPEC v4 § 1.1, K3-DELTA D2): every
`threading.Thread` the app starts was made either by a declared start (`window_idle.thread`: it carries its dispatch)
or at a site `tests/tiers_pending.py` lists; any other made at the app's or a public module's source is a violation
(`window_idle.violation`), failed by the test that owns it. A thread made by a test, pytest, Python itself or a
library is exempt. The site is the first frame outside threading (and its Timer / subclasses' `__init__`s): the
file from the top and the function, dotted as the scan names it (`Class.method.inner`; a lambda, a comprehension
its function's).
"""
import contextlib
import os
import sys
import threading

from app.services import window_idle
from tests import tier_sites
from tests.tiers_pending import PENDING

_THREADING = os.path.normcase(threading.__file__)
_ROOT = os.path.normcase(tier_sites.ROOT) + os.sep
_SCANNED = tuple(s if s.endswith(".py") else s + "/" for s in tier_sites.SCANNED)
LISTED = frozenset((path, func) for path, func, kind, _callee, _target in PENDING if kind in ("thread", "queue"))
_depth = [0]
_THREAD = threading.Thread     # the real class, at import (before any test can put a fake in its name)
_STEPS = ("<locals>", "<lambda>", "<listcomp>", "<dictcomp>", "<setcomp>", "<genexpr>")


def _made_at():
    """(file from the top, function) of the first frame outside threading, or None outside the scanned sources."""
    f = sys._getframe(2)
    while f is not None and os.path.normcase(f.f_code.co_filename) == _THREADING:
        f = f.f_back
    if f is None:
        return None
    path = os.path.normcase(f.f_code.co_filename)
    if not path.startswith(_ROOT):
        return None
    rel = path[len(_ROOT):].replace(os.sep, "/")
    if not rel.startswith(_SCANNED) or "/tests/" in rel:
        return None
    func = ".".join(p for p in f.f_code.co_qualname.split(".") if p not in _STEPS) or "<module>"
    return rel, func


def _install():
    """The count's two wrappers put on the class, once a process, and left there: they count only while `counting`
    lasts. Taken off after each test they came back: a test that patches `Thread.start` keeps the wrapper it found as
    the one to put back, and its undo runs after the count's end — one more wrapper each time (train 160, GitHub's
    core 1/8: one start, two violations)."""
    # The one real class, kept: a test may put a fake in its name (`monkeypatch.setattr(threading, "Thread", Now)`)
    # and undo it only after the count ends — patched through the name, the wrapper would land on the fake
    # (HIER-DECLARE s2: GitHub's run, test_connect_session_window's `Now`, test_telemetry_url's `_Inline`)
    cls = _THREAD
    init, start = cls.__init__, cls.start

    def made(self, *args, **kwargs):
        init(self, *args, **kwargs)
        if _depth[0]:
            self._surasura_made_at = _made_at()

    def started(self):
        site = getattr(self, "_surasura_made_at", None) if _depth[0] else None
        if site is not None and site[1].endswith(".__init__") and (site[0], site[1][:-9]) in LISTED:
            site = None                             # (a class of Thread's: the scan names its class)
        if site is not None and not hasattr(self, "surasura_dispatch") and site not in LISTED \
                and site[0] != "app/services/window_idle.py":
            window_idle.violation(f"thread {self.name!r} started with no tier: made at {site[0]}:{site[1]}, "
                                  f"neither declared (window_idle.thread) nor in tests/tiers_pending.py",
                                  f"{site[0]}:{site[1]}")
        return start(self)

    cls.__init__, cls.start = made, started


_install()


@contextlib.contextmanager
def counting():
    """While it lasts, each Thread made records where; each start of one made at an undeclared app site is a
    violation. Inside another (the conftest's, around every test): the same count, never a second."""
    _depth[0] += 1
    try:
        yield
    finally:
        _depth[0] -= 1
