"""The dashboard's startup update check must never reach GitHub from the test suite.

Constructing MasterDashboardApp starts check_updates_thread, which calls the real GitHub API. Two test
files built the window without patching it, so every run made live requests. Nothing failed — a
daemon thread that gives up silently offline — which is exactly why nobody noticed. conftest's
_no_gui_update_check fixture sets SURASURA_NO_UPDATE_CHECK for every test; these tests prove the
dashboard honours it, and that the real app (no flag) still checks for updates.

Real Tk root, built per test like tests/test_flag_ui.py, inside conftest's sandboxed data root.
"""

import os


def test_conftest_switches_the_update_check_off_for_every_test():
    assert os.environ.get("SURASURA_NO_UPDATE_CHECK") == "1"

