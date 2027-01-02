"""When nobody presses Generate, who notices that one is owed (GENERATE-OWES, session 3; `app/services/replan_host.py`).

What a wrong answer would cost:
  * *Spoilers* (or any setting a run reads) changed, and the later episodes' sentences stay on the list: nothing was told
    (walk J3: no Generate in 100 s, Connect at rest or at work);
  * the other way: a Generate at every plain start, one that asks itself again, or the words Anki brought in let through
    while *Generate when Anki adds known words* is off.
One real Generate per language on the plan file's small Japanese and Chinese libraries (`made`).
"""
import json
import os
import threading
import time

import pytest

from app import analyzer, anki_sync, path_utils, run_args, settings_manager, settings_placement
from app.services import journey as J
from app.services import replan_host as R
from tests import services_helpers as h
from tests.test_generate_owes import _generate, made  # noqa: F401  (the fixture)

FROM_ANKI = {"ja": "羅針盤", "zh": "指南针"}


def _write(settings, **changes):
    """settings.json with `changes` (dotted `logic.…` keys) over it -> the settings."""
    out = json.loads(json.dumps(settings))
    for key, value in changes.items():
        at = out
        *parts, last = key.split("__")
        for part in parts:
            at = at.setdefault(part, {})
        at[last] = value
    h.write_settings(out)
    return out


def _anki_brings(language):
    """A word a known-words sync adds: its own entry, no mark of the learner's hand."""
    path = anki_sync._known_path(language)
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    data["words"].append(anki_sync._entry(FROM_ANKI[language], None, language, anki_sync._now_iso()))
    anki_sync._atomic_write_bytes(path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


def test_a_plain_start_owes_nothing_a_changed_spoilers_does_and_its_generate_settles_it(made):  # noqa: F811
    language, settings, controller = made
    assert not R.settings_moved(language)
    assert not R.journey_pending(language), "a plain start"
    for mode in ("next", "none"):
        changed = _write(settings, logic__spoilers=mode)
        assert R.settings_moved(language) and R.journey_pending(language), "the look after it, and a later focus's"
    _write(settings, logic__spoilers="allowed")
    assert not R.settings_moved(language), "put back before a run: nothing is owed"
    _write(settings, logic__spoilers="none")
    _generate(controller, changed, language)
    assert not R.settings_moved(language) and not R.journey_pending(language), "once, never again for the same change"


def test_every_setting_says_what_the_run_signature_says(made):  # noqa: F811
    # told for just those the next run would read otherwise: a coverage target while the level picks tells nobody
    language, settings, _controller = made
    args = analyzer.parse_analysis_args(run_args.analyzer_args(settings_manager.load_settings(), language)[1:])
    before = analyzer.run_signature_parts(language, [], args)
    told = 0
    for key in [k for k in settings_placement.PLACED if settings_placement.kind(k, language) == "analysis"]:
        if key == "target_language":
            continue
        value = settings_manager.load_settings()
        for part in key.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        other = (not value if isinstance(value, bool) else value + 1 if isinstance(value, (int, float)) else
                 {"logic.spoilers": "none", "logic.selection.band": "rare", "zh_script": "s"}.get(key, value))
        now = _write(settings, **{key.replace(".", "__"): other})
        args = analyzer.parse_analysis_args(run_args.analyzer_args(settings_manager.load_settings(), language)[1:])
        parts = analyzer.run_signature_parts(language, [], args)
        want = (parts["settings"], parts["args"]) != (before["settings"], before["args"])
        assert R.settings_moved(language) is want, (key, now)
        told += want
    assert told > 10
    h.write_settings(settings)
    _write(settings, app_theme="Paper")
    assert not R.settings_moved(language), "a look no run reads"


def test_no_plan_another_languages_or_settings_that_cant_be_read_ask_nothing(made, monkeypatch):  # noqa: F811
    language, settings, _controller = made
    _write(settings, logic__spoilers="none")
    assert R.settings_moved(language)
    assert not R.settings_moved("zh" if language == "ja" else "ja"), "the results on disk are another language's"
    with open(h.settings_path(), "w", encoding="utf-8") as f:
        f.write('{"logic": {"spoi')
    try:
        assert not R.settings_moved(language)
    except Exception:
        pass                                    # (said and let go by the host's look: never a Generate on a guess)
    _write(settings, logic__spoilers="none")
    os.remove(J.plan_file())
    assert not R.settings_moved(language)


# --- the whole way: the window's calls, the real looks, the keeper, the real controller ---------------------------- #
class _Settings:
    """The window's settings service, as far as `Replan` asks it: the file as it stands."""

    def get(self):
        return settings_manager.load_settings()

    def automation(self):
        return settings_manager.automation(self.get())


@pytest.fixture
def window(made, monkeypatch):  # noqa: F811
    """`open()` -> a window's `Replan` over the library `made` made, its Generates recorded (a test ends them)."""
    from app import replan_preview
    from app.services.generate import GenerateController
    from app.services.jobs import JobRegistry
    from tests.test_services_replan_host import _Launches, _Opener
    language, settings, controller = made
    monkeypatch.setattr(replan_preview, "automation_on", lambda _s, _l: False)      # no helper: only the looks
    opened = []

    class Window:
        pass

    def open_window(registry=None):
        w = Window()
        w.registry = registry or JobRegistry()
        w.controller = GenerateController(w.registry, settle=0)
        w.launches = _Launches()
        w.replan = R.Replan(w.registry, w.controller, _Settings(), language, opener=_Opener(),
                            keeper_options={"launcher": w.launches, "battery": lambda: False})
        opened.append(w)

        def asks(seconds=2.0):
            """The Generates asked for once every look is through and the quiet time is over."""
            assert w.replan.host.worker.idle(30)
            h.until(lambda: w.launches.count() > 0 or not w.replan.generate_coming(), 30)
            h.until(lambda: w.launches.count() > 0, seconds)
            return w.launches.count()
        w.asks = asks
        return w
    window = Window()
    window.language, window.settings, window.real, window.open = language, settings, controller, open_window
    yield window
    for w in opened:
        for run in w.launches.runs:
            if not run.done:
                run.ended(0)
        w.replan.closing()


@pytest.mark.parametrize("connect", ["at rest", "at work"])
def test_a_changed_spoilers_brings_one_generate_with_connect_at_rest_and_at_work(window, connect):
    # walk J3, 23:05: chosen with Connect just at rest (ja) and at work (zh), no Generate in 100 s. At work it waits for
    # the next episode boundary, and Connect is told that it waits (GEN-YIELD)
    from app import locks
    from app.services import gentle as G
    from app.services import jobs
    from tests.connect.test_gen_yield import _World
    world = _World(gentle=True)
    try:
        mining = world.mining() if connect == "at work" else None
        w = window.open(world.registry)
        for mode in ("next", "none"):                      # two changes in the quiet time: one Generate
            _write(window.settings, logic__spoilers=mode)
            w.replan.settings_changed()
        assert w.replan.generate_coming(), "the button may say that it comes"
        if mining is not None:
            assert h.until(lambda: world.registry.live("generate"), 30) and not w.launches.runs
            assert world.registry.live("generate")[0].reason == G.TURN.format(label="Making cards")
            world.later()
            assert locks.in_use(G.GENERATE_WAITS), "Connect stops for it between two episodes"
            assert world.registry.live(jobs.CONNECT_KIND), "never in the middle of one"
            mining.finish()
        assert w.asks() == 1
        time.sleep(0.6)
        assert w.launches.count() == 1 and len(world.registry.live("generate")) == 1
    finally:
        world.g.close()
        G._current[0] = None


def test_a_setting_told_though_no_run_reads_it_just_now_asks_nothing(window):
    w = window.open()
    _write(window.settings, app_theme="Paper")
    w.replan.settings_changed()
    assert w.asks(1.0) == 0 and not w.replan.generate_coming()
    _anki_brings(window.language)                           # Anki's words, their switch off, and then such a setting
    _write(window.settings, app_theme="Midnight")
    w.replan.settings_changed()
    assert w.asks(1.0) == 0, "never a way in for the words that wait for their own switch"
    _write(window.settings, logic__automation=False, logic__spoilers="none")
    w.replan.settings_changed()
    assert w.asks(1.0) == 0, "the automation off: as before"


def test_a_generate_stopped_by_hand_is_asked_for_again_at_a_focus(window):
    w = window.open()
    _write(window.settings, logic__spoilers="none")
    w.replan.settings_changed()
    assert w.asks() == 1
    w.launches.runs[0].ended(1)                             # stopped, or cut off: no list made with the setting
    assert h.until(lambda: w.controller.state().state not in J.IN_FLIGHT, 5)
    w.replan.keeper._rest_until = 0.0
    w.replan.activated()
    assert h.until(lambda: w.launches.count() == 2, 30)
