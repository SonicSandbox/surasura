""""Skip this version" means skip — and can be undone; a failed update is not a skip.

The user pressed Skip this version on 2.3 by accident (2026-09-25). One setting, `skipped_version`, also
marked an in-app update that had FAILED, so the two were handled alike: the next launch still offered
2.3 in the footer, its dialog called it "a larger update", and Download opened the release page — no
way back to the one-click update. Now:

  * a skipped version is not offered at all; a newer release is, in one click;
  * Settings → Data & System shows "v2.3 skipped — Offer again" while the skip still matters, and
    pressing it brings the one-click offer back;
  * a failed version keeps its own mark (`failed_update_version`): offered as a download, and the
    dialog says why.

Headless like tests/test_update_failure_report.py — the dashboard is built with __new__ (no Tk) — except
the Settings button test, which needs one real ttk.Button. Nothing here goes online: the release check
is replaced by an UpdateInfo.
"""
import inspect


def test_neither_mark_forces_a_reanalysis():
    # A failed update, or a skip, must not re-analyse the whole library on the next Generate.
    from app import analyzer
    source = inspect.getsource(analyzer.settings_signature)     # the run signature's settings part (P3.3 extract)
    for key in ("skipped_version", "failed_update_version"):
        assert f'"{key}"' in source, f"{key} must be excluded from the run signature"

