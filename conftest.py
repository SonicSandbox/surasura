"""Read by pytest before any test folder's own conftest, and before a suite's package is imported: a module's `__init__`
may import sqlite3 (modules/ukai's does), and whoever does first chooses the SQLite of the whole run. So the one the
program ships is loaded here, whoever starts the suite (tests/open_guard_site/shipped_sqlite.py). Nothing else belongs
here: the guards are tests/harness_guards.py's, which also checks the version and stops a run that isn't on it."""
from tests.open_guard_site import shipped_sqlite

try:
    shipped_sqlite.load()
except OSError:         # (missing, or not loadable: tests/harness_guards.py stops the run and says why)
    pass
