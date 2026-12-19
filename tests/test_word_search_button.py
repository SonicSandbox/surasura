"""The ⌕ word lookup (Nadeshiko), on the journey page, and its two settings.

There is no JS engine in this suite, so the page is a string contract: these tests assert the literal rules survive
(test_journey_page.py holds that the lookup is the page's one link off the machine). The journey page's switch and
category reaching the page and re-rendering it is test_journey_cutover's
`test_the_lookups_switch_and_category_reach_the_page_and_re_render_it`. The old page's ⌕ button and its `\\` hotkey
(`templates/web_app.html`) retired with that page (WEBAPP-RETIRE, 3.0.29; Zen's, which had none, with J-RETIRE).
"""

import os

import pytest


@pytest.fixture
def page(project_root):
    with open(os.path.join(project_root, "templates", "journey", "page.html"), encoding="utf-8") as f:
        return f.read()


# --- the settings: toggle + category ----------------------------------------------------------- #

def test_defaults_exist_and_are_on_and_unfiltered():
    """A feature that shipped visible must stay visible for anyone who never opens Settings."""
    from app.settings_manager import DEFAULT_SETTINGS
    assert DEFAULT_SETTINGS["word_search_enabled"] is True
    assert DEFAULT_SETTINGS["word_search_category"] == "all"


def test_dashboard_offers_every_category():
    """The stored keys are sent to Nadeshiko verbatim as ?category=, so they are a contract."""
    from app.main import MasterDashboardApp
    assert list(MasterDashboardApp.WORD_SEARCH_LABELS) == ["all", "anime", "liveaction", "youtube"]


def test_unknown_category_label_falls_back_to_all():
    from app.main import MasterDashboardApp
    assert MasterDashboardApp._word_search_key("Anime") == "anime"
    assert MasterDashboardApp._word_search_key("Not a real option") == "all"


def test_toggle_hides_the_button_entirely(page):
    """'If not, it wont show' — the link is never built, which is also what makes its key inert."""
    assert "const look = lookOn() ? `<a class=\"ib\" href=\"https://nadeshiko.co/en/search/${encodeURIComponent(w[0])}" in page


def test_all_appends_no_query_other_categories_do(page):
    """'all' is the absence of a filter, so the plain URL must stay plain; a kind the page doesn't offer adds nothing."""
    assert 'const LOOK_KINDS = ["all", "anime", "liveaction", "youtube"];' in page
    assert ('const lookQuery = () => { const k = HS.lookup_category; return LOOK_KINDS.includes(k) && k !== "all" ? '
            '`?category=${encodeURIComponent(k)}` : ""; };') in page


def test_missing_setting_keeps_the_old_behaviour(page):
    """A page whose head has no `lookup` (rendered before the switch reached it) shows the ⌕: only `false` hides it."""
    assert 'HS.lookup !== false' in page


def test_zh_s_a_chinese_report_has_no_lookup_button(page):
    """Zh-S (2026-11-09): Nadeshiko holds Japanese sentences only, so a Chinese word sent there finds nothing (or a
    Japanese word written alike). The one switch the ⌕ and its key share says no for a Chinese journey."""
    assert 'const lookOn = () => LANG === "ja" && HS.lookup !== false;' in page


def test_category_is_validated_before_injection():
    """A hand-edited settings.json must not be able to put arbitrary text into the page's URL: a category the page
    doesn't offer reads as All (`journey_settings.lookup_values`, what the journey page's head carries)."""
    from app.services.journey_settings import LOOKUP_KINDS, lookup_values
    assert tuple(LOOKUP_KINDS) == ("all", "anime", "liveaction", "youtube")
    assert lookup_values({"word_search_category": "anime'><script>alert(1)</script>"})["lookup_category"] == "all"
    assert lookup_values({"word_search_category": "anime"})["lookup_category"] == "anime"


# --- the dashboard round-trip ------------------------------------------------------------------ #

def test_settings_round_trip_through_the_dashboard(tmp_path, monkeypatch):
    """load -> vars -> save must preserve both keys. A typo in either name fails silently: the
    control would work for the session and forget the choice on restart.

    Builds the real settings window (as test_flag_ui.py does) so the widgets are constructed too.
    """
    import tkinter as tk
    from app import settings_manager

    # Never write the developer's settings.json — testing.md §5.1.
    monkeypatch.setattr(settings_manager, "SETTINGS_FILE", str(tmp_path / "settings.json"),
                        raising=False)
    saved = {}
    monkeypatch.setattr(settings_manager, "save_settings", lambda s, **k: saved.update(s))
    monkeypatch.setattr(settings_manager, "load_settings",
                        lambda: {**settings_manager.get_default_settings(),
                                 "word_search_enabled": False,
                                 "word_search_category": "liveaction"})

    from app.main import MasterDashboardApp
    root = tk.Tk()
    root.withdraw()
    try:
        app = MasterDashboardApp(root)
        app.create_settings_window()

        # load_settings() ran during construction — the stored values must have reached the vars.
        assert app.var_word_search.get() is False
        assert app.var_word_search_category.get() == "liveaction"

        app.var_word_search.set(True)
        app.var_word_search_category.set("anime")
        app.save_settings()

        assert saved.get("word_search_enabled") is True
        assert saved.get("word_search_category") == "anime"
    finally:
        root.destroy()


def test_unknown_stored_category_falls_back_rather_than_breaking(tmp_path, monkeypatch):
    """A hand-edited or downgraded settings.json must not leave the combobox in a dead state."""
    import tkinter as tk
    from app import settings_manager

    monkeypatch.setattr(settings_manager, "save_settings", lambda s, **k: None)
    monkeypatch.setattr(settings_manager, "load_settings",
                        lambda: {**settings_manager.get_default_settings(),
                                 "word_search_category": "podcast"})

    from app.main import MasterDashboardApp
    root = tk.Tk()
    root.withdraw()
    try:
        app = MasterDashboardApp(root)
        assert app.var_word_search_category.get() == "all"
    finally:
        root.destroy()


# --- signature pairing (the part that silently breaks) ------------------------------------------ #

def test_settings_re_render_but_never_re_analyze():
    """Both keys are INJECTED, so they belong in the render signature and must be excluded from the
    run signature. Get this pair wrong and you either serve a stale report (missing from render) or
    force a full library re-analysis for a display toggle (present in run).
    """
    import inspect
    from app import analyzer
    run_src = inspect.getsource(analyzer.settings_signature)    # the run signature's settings part (P3.3 extract)
    for key in ("word_search_enabled", "word_search_category"):
        assert key in run_src, f"{key} missing from the run signature's non-analysis exclusions"
    # the render half: the signature moves (the next test; the journey page reads them through `lookup_values`)


def test_changing_a_setting_changes_the_render_signature(monkeypatch):
    """The exclusion list is only half of it — prove the render fingerprint actually moves."""
    import argparse
    from app import analyzer, settings_manager

    args = argparse.Namespace()
    base = dict(settings_manager.get_default_settings())

    def _with(**over):
        merged = {**base, **over}
        monkeypatch.setattr(settings_manager, "load_settings", lambda: merged)
        return analyzer.compute_render_signature(args)

    default = _with()
    assert _with(word_search_enabled=False) != default
    assert _with(word_search_category="anime") != default
    assert _with(word_search_category="all") == default
