"""When nobody presses Generate, who notices that one is owed (GENERATE-OWES, session 3; `app/services/replan_host.py`).

What a wrong answer would cost:
  * *Spoilers* (or any setting a run reads) changed, and the later episodes' sentences stay on the list: nothing was told
    (walk J3: no Generate in 100 s, Connect at rest or at work);
  * a ✓ made just before the window closed: the word still on the list at the next start, for good;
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
from app.services import word_marks
from tests import services_helpers as h
from tests.test_generate_owes import NEW, _files, _generate, made  # noqa: F401  (the fixture)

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
    assert not R.journey_pending(language) and not R.start_pending(language), "a plain start"
    for mode in ("next", "none"):
        changed = _write(settings, logic__spoilers=mode)
        assert R.settings_moved(language) and R.journey_pending(language), "the look after it, and a later focus's"
    _write(settings, logic__spoilers="allowed")
    assert not R.settings_moved(language), "put back before a run: nothing is owed"
    _write(settings, logic__spoilers="none")
    _generate(controller, changed, language)
    assert not R.settings_moved(language) and not R.start_pending(language), "once, never again for the same change"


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
    assert not R.settings_moved(language) and not R._marks_moved(language)


@pytest.mark.parametrize("mark", ["known", "ignore", "learning"])
def test_a_mark_just_before_a_close_is_owed_at_the_next_start(made, mark):  # noqa: F811
    language, settings, controller = made
    word = NEW[language]
    if mark == "learning":                      # a word known already, taken back
        with open(anki_sync._known_path(language), encoding="utf-8-sig") as f:
            word = json.load(f)["words"][0]["dictForm"]
    assert word_marks.apply(language, [(word, mark)]).done
    assert R.start_pending(language), "the window was closed before its list was made"
    assert not R.journey_pending(language), "a focus asks as before: the window told its keeper of the mark itself"
    _generate(controller, settings, language)
    assert not R.start_pending(language), "one Generate, and the start after it is a plain one"


def test_a_mark_the_last_run_read_and_then_taken_back_is_owed_too(made):  # noqa: F811
    # ✓, its Generate, Undo, the close: no entry of ours is left to see, yet the word is missing from the list
    language, settings, controller = made
    done = word_marks.apply(language, [(NEW[language], "known")])
    _generate(controller, settings, language)
    assert not R.start_pending(language)
    assert word_marks.undo(language, done.undo_id).done
    assert R.start_pending(language)


def test_the_words_anki_brought_wait_for_their_own_switch(made):  # noqa: F811
    language, settings, _controller = made
    _anki_brings(language)
    assert not R.start_pending(language), "*Generate when Anki adds known words* is off: the learner's own choice"
    _write(settings, anki_auto_generate=True)
    assert R.start_pending(language), "on: the sync's Generate the close cut off"
    _write(settings, anki_auto_generate=False)
    assert word_marks.apply(language, [(NEW[language], "known")]).done
    assert R.start_pending(language), "a mark of the learner's beside them is owed either way"


def test_a_run_cut_off_leaves_no_word_of_what_it_read(made):  # noqa: F811
    # a run reads the ✓, lets its record go, and dies: the record may not say the list holds it
    from app import token_index
    language, _settings, _controller = made
    first = word_marks.apply(language, [(NEW[language], "known")])
    store = token_index.open_store(language)
    try:
        token_index.RunLists(store, *_files(language)).let_go()     # (cut off: it never keeps)
        assert word_marks.undo(language, first.undo_id).done and R.start_pending(language), \
            "the list may be half that run's: the mark taken back since is no *nothing moved*"
        assert word_marks.apply(language, [(NEW[language], "known")]).done
        run = token_index.RunLists(store, *_files(language))
        run.let_go()
        assert R.start_pending(language)
        done = word_marks.apply(language, [(FROM_ANKI[language], "known")])     # ... a ✓ lands while it reads
        run.keep((None, None))
        assert token_index.read_meta_text(language, token_index.RUN_HAND_META) not in ("", None)
        assert R.start_pending(language), "the run that ended never read the later one"
        assert word_marks.undo(language, done.undo_id).done
    finally:
        store.close()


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


def test_a_start_after_such_a_close_generates_once_and_a_plain_one_never(window):
    w = window.open()
    w.replan.start()
    w.replan.activated()
    assert w.asks(1.0) == 0, "a plain start, and its first focus"
    w.replan.closing()
    assert word_marks.apply(window.language, [(NEW[window.language], "known")]).done     # the mark, then the close
    w = window.open()
    w.replan.start()
    w.replan.activated()
    assert w.asks() == 1 and w.launches.runs[0].quiet
    _generate(window.real, window.settings, window.language)
    w = window.open()
    w.replan.start()
    assert w.asks(1.0) == 0


def test_a_language_opened_again_asks_as_a_start_does(window):
    # ✓, then the other language before the list is made: the mark's language coming back is its next start
    w = window.open()
    other = "zh" if window.language == "ja" else "ja"
    w.replan.language_changed(other)
    assert word_marks.apply(window.language, [(NEW[window.language], "known")]).done
    w.replan.language_changed(window.language)
    assert w.asks() == 1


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
