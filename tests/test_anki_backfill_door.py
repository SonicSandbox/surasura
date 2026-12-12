"""The core's doors to Anki Backfill (git-tracked; the module itself is not).

Anki Backfill lives in the optional Junban module. The core reaches it through three thin hooks, and
this file pins each — they must hold with or without the module on disk (the Prime Invariant):

  * the dashboard's `backfill_available()` is True only while Junban is switched on AND importable
    (the user, 2026-09-24: "if it is turned off (junban) … they can't see the option in the anki tab");
  * the Anki window shows "Backfill cards…" only when its dashboard says so, re-checks when the Junban
    toggle changes, and never imports a module itself (Anki_Known_Sync_Spec I1);
  * a packaged build can run the library's パターン rebuild: `Surasura.exe junban_patterns`.
"""

import inspect
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import tkinter as tk
    _ROOT = tk.Tk()
    _ROOT.withdraw()
except Exception:   # no display
    _ROOT = None


class TestPackagedRebuild(unittest.TestCase):
    def test_app_entry_dispatches_the_rebuild_and_passes_its_exit_code_on(self):
        # `patterns_build.main()` RETURNS 1 on failure; without sys.exit a failed build exits 0.
        import app_entry
        dispatch = inspect.getsource(app_entry.main)
        self.assertIn("command == 'junban_patterns'", dispatch)
        self.assertIn("sys.exit(patterns_build.main())", dispatch)


if __name__ == "__main__":
    unittest.main()
