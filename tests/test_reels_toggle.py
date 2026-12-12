"""
Reels' settings (settings_manager) without the Reels module (the 2.x dashboard's half is retired: lean 1).

Reels is shelved (3.0.18): its folder is no longer in the tree, and the tests that faked it went with it. What
stays is what the core must keep true without it: the Reels settings are module-owned (absent from the core
defaults), the button stays hidden, and opening it is a silent no-op.
"""

import unittest

from app import settings_manager


class TestReelsSettingsDefaults(unittest.TestCase):
    def test_settings_are_module_owned_not_core(self):
        """Reels settings belong to the optional module, so they must NOT be in core defaults."""
        defaults = settings_manager.get_default_settings()
        self.assertNotIn("enable_reels", defaults)
        for key in ("reels_context_cues", "reels_max_folder_gb", "reels_words_per_part",
                    "reels_port", "reels_output_dir"):
            self.assertNotIn(key, defaults)

    def test_no_reels_key_leaks_into_the_core_defaults_at_all(self):
        """A build without the module must never see or persist any of them."""
        leaked = [k for k in settings_manager.get_default_settings() if "reels" in k.lower()]
        self.assertEqual(leaked, [])


if __name__ == '__main__':
    unittest.main()
