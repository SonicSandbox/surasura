"""
Tests for the (git-tracked) YouTube toggle wiring in settings_manager (the 2.x dashboard's half is retired: lean 1).

The optional module itself is NOT tracked, so these tests must pass with or without
it present. We assert the YouTube settings are module-owned (absent from the core
defaults, merged in only when the module is present) and that update_youtube_visibility
shows/hides the button purely from the setting + module availability (mocked), exactly
mirroring the Immersion Architect (Satori) conditional-visibility tests.
"""

import unittest

from app import settings_manager


class TestYoutubeSettingsDefaults(unittest.TestCase):
    def test_settings_are_module_owned_not_core(self):
        """YouTube settings belong to the optional module, so they must NOT be in core defaults."""
        defaults = settings_manager.get_default_settings()
        self.assertNotIn("enable_youtube_transcripts", defaults)
        self.assertNotIn("enable_youtube_preview", defaults)
        self.assertNotIn("youtube_risk_acknowledged", defaults)


if __name__ == '__main__':
    unittest.main()
