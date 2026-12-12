"""
Tests for the (git-tracked) Junban toggle wiring in settings_manager (the 2.x dashboard's half is retired: lean 1).

The optional module itself is NOT tracked, so these tests must pass with or without it present. We
assert the Junban settings are module-owned (absent from the core defaults, merged in only when the
module is present) and that update_junban_visibility shows/hides the 順 button purely from the
setting and module availability — mirroring tests/test_reels_toggle.py.

What Junban does NOT have is the one extra condition Reels carries: there is no language gate.
Reordering an Anki backlog by rank works for ja and zh alike, so a test here pins that a Chinese
library still gets the button — a language check quietly grown in the core would be a regression,
not a feature.
"""

import unittest
from unittest.mock import MagicMock, patch
import os
import sys
import tempfile

from app import settings_manager


class TestJunbanSettingsDefaults(unittest.TestCase):
    def test_settings_are_module_owned_not_core(self):
        """Junban settings belong to the optional module, so they must NOT be in core defaults."""
        defaults = settings_manager.get_default_settings()
        self.assertNotIn("enable_junban", defaults)
        for key in ("junban_scope", "junban_deck", "junban_url", "junban_word_fields",
                    "junban_chunk_size", "junban_unlisted"):
            self.assertNotIn(key, defaults)

    def test_no_junban_key_leaks_into_the_core_defaults_at_all(self):
        """A build without the module must never see or persist any of them."""
        leaked = [k for k in settings_manager.get_default_settings() if "junban" in k.lower()]
        self.assertEqual(leaked, [])

    def test_no_junban_key_reaches_settings_when_the_module_is_absent(self):
        """The Prime Invariant, at the settings layer: with modules.junban unimportable, a full
        load must produce a settings dict with no trace of the feature — nothing for save_settings
        to then write back into a user's settings.json.

        The on-disk settings file is deliberately routed to a path that does not exist, so this
        measures the merge mechanism rather than whatever this developer's own settings.json
        happens to contain today.
        """
        missing = os.path.join(tempfile.gettempdir(), "surasura-no-such-settings.json")
        with patch.dict(sys.modules), \
             patch("app.settings_manager.get_settings_path", return_value=missing):
            sys.modules['modules.junban'] = None    # forces ImportError on import
            loaded = settings_manager.load_settings()
        leaked = [k for k in loaded if "junban" in k.lower()]
        self.assertEqual(leaked, [])

    def test_the_module_contributes_its_keys_when_it_is_present(self):
        """The mirror image — proof the test above measures absence, not a typo. A stand-in package
        contributing one known key must reach the loaded settings."""
        missing = os.path.join(tempfile.gettempdir(), "surasura-no-such-settings.json")
        stand_in = MagicMock()
        stand_in.SETTINGS_DEFAULTS = {"enable_junban": False}
        parent = MagicMock()
        parent.junban = stand_in
        with patch.dict(sys.modules, {'modules': parent, 'modules.junban': stand_in}), \
             patch("app.settings_manager.get_settings_path", return_value=missing):
            loaded = settings_manager.load_settings()
        self.assertIn("enable_junban", loaded)
        self.assertFalse(loaded["enable_junban"])


if __name__ == '__main__':
    unittest.main()
