# SPDX-License-Identifier: GPL-3.0-or-later
"""
Public contract of the YouTube Downloader module.

The core app depends on this surface: the settings it contributes (SETTINGS_DEFAULTS)
and its launch entry point (open_downloader; the preview retired, PREVIEW-RETIRE 3.0.28). These live in the module's
own suite because they describe the module's API, not the core wiring.
"""
import unittest

import modules.youtube_downloader as yt


class TestModuleContract(unittest.TestCase):
    def test_settings_defaults_shape(self):
        """The module declares its settings. The transcript downloader is ON by default (owner
        choice — shown whenever the module is bundled); the risk-ack stays OFF. The preview's switch is gone
        (PREVIEW-RETIRE, 3.0.28): a default would put it back in every settings.json a window saves."""
        self.assertIsInstance(yt.SETTINGS_DEFAULTS, dict)
        for key in ("enable_youtube_transcripts", "youtube_risk_acknowledged"):
            self.assertIn(key, yt.SETTINGS_DEFAULTS)
        self.assertNotIn("enable_youtube_preview", yt.SETTINGS_DEFAULTS)
        self.assertTrue(yt.SETTINGS_DEFAULTS["enable_youtube_transcripts"], "transcripts on by default")
        self.assertFalse(yt.SETTINGS_DEFAULTS["youtube_risk_acknowledged"], "risk-ack stays off")

    def test_launch_entry_points_are_callable(self):
        """The core dashboard calls this thin entry point; it must exist and be callable. The preview's is gone
        with its window and its scoring child."""
        self.assertTrue(callable(yt.open_downloader))
        self.assertFalse(hasattr(yt, "open_preview"))
        for name in ("preview", "preview_gui", "preview_child", "qt_preview"):
            with self.assertRaises(ImportError, msg=name):
                __import__(f"modules.youtube_downloader.{name}")


if __name__ == "__main__":
    unittest.main()
