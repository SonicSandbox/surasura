"""READ-TRIES: settings.json read in the moment it is replaced gives the learner's settings, never the defaults.

The window writes settings.json whole (`os.replace`) at any time, a moment before it starts a Generate too. On Windows
an open in those milliseconds is refused: `load_settings` then answered the defaults, and the analyzer, which reads it
first as it is imported, made the list with them and signed it as the learner's. What a wrong answer costs: a list at
another level than the one picked, words gone from it, with nothing said. The analyzer runs as the window's child does.
"""
import builtins
import json
import os
import subprocess
import sys

import pytest

from app import analyzer, settings_manager
from tests import cli_helpers as h

LANGS = pytest.mark.parametrize("lang", ["ja", "zh"])
MINE = {"weights": {"high": 77}, "context": {"min_chars": 3, "max_chars": 44}, "tiers": {"thresholds": [11, 22, 33, 44]}}
# the child: after `after` opens of settings.json, the next `times` are refused, as while `os.replace` is at work
CHILD = """
import builtins, json, os, sys
(after, times), opened, real = json.loads(sys.argv[1]), [0], builtins.open
def refusing(file, *a, **k):
    if os.path.basename(str(file)) == "settings.json":
        opened[0] += 1
        if after < opened[0] <= after + times:
            raise PermissionError(13, "Permission denied", file)
    return real(file, *a, **k)
builtins.open = refusing
from app import analyzer
if sys.argv[2] == "look":
    print("LOOK" + json.dumps([analyzer.LOGIC["context"]["min_chars"], analyzer.LOGIC["tiers"]["thresholds"], analyzer.WEIGHT_HIGH]))
    sys.exit(0)
sys.argv = ["analyzer", *sys.argv[2:]]
code = analyzer.main()
print("LOOK" + json.dumps([analyzer.LOGIC["context"]["min_chars"], analyzer.LOGIC["tiers"]["thresholds"], analyzer.WEIGHT_HIGH]))
sys.exit(code or 0)
"""


def _settings(lang):
    return h.write_settings(target_language=lang, level="native", logic=MINE)


def _child(times, *args, after=0):
    got = subprocess.run([sys.executable, "-X", "utf8", "-c", CHILD, json.dumps([after, times]), *args], cwd=h.PROJECT_ROOT,
                         env=h.child_env(PYTHONIOENCODING="utf-8"), capture_output=True, text=True, encoding="utf-8",
                         timeout=200)
    seen = [json.loads(line[4:]) for line in got.stdout.splitlines() if line.startswith("LOOK")]
    return got, seen[-1] if seen else None


def _list():
    path = os.path.join(h.root(), "results", "priority_learning_list.csv")
    return open(path, "rb").read() if os.path.exists(path) else None


@LANGS
def test_the_learners_settings_come_back_though_the_file_is_replaced_just_then(monkeypatch, lang):
    _settings(lang)
    path, opened, real = settings_manager.get_settings_path(), [], builtins.open

    def refusing(file, *a, **k):
        if str(file) == path and not opened:
            opened.append(file)
            raise PermissionError(13, "Permission denied", file)
        return real(file, *a, **k)
    monkeypatch.setattr(builtins, "open", refusing)
    got = settings_manager.load_settings()
    assert opened and (got["target_language"], got["level"]) == (lang, "native")
    assert got["logic"]["context"]["max_chars"] == 44 and got["logic"]["tiers"]["thresholds"] == [11, 22, 33, 44]


@LANGS
def test_the_analyzers_own_copy_is_the_learners_too(lang):
    _settings(lang)
    _got, seen = _child(1, "look")
    assert seen == [3, [11, 22, 33, 44], 77], _got.stderr[-800:]


@LANGS
def test_held_longer_as_it_starts_a_run_reads_them_again_before_it_makes_the_list(lang):
    # the import's two reads give up (a virus scan on the new file); the run waits, then has the learner's own
    h.seed_library(lang)
    _settings(lang)
    got, seen = _child(12, "--language", lang, "--progress-json")
    assert got.returncode == 0, got.stderr[-800:]
    assert seen == [3, [11, 22, 33, 44], 77] and _list()


@LANGS
@pytest.mark.parametrize("after", [1, 2, 3])
def test_held_only_once_the_run_has_begun_the_list_is_still_the_learners(lang, after):
    # the import read them; a new hold, longer than one read's tries, comes later in the run: the same settings as the
    # run before, so nothing to do (the defaults would sign another list, and write it)
    h.seed_library(lang)
    _settings(lang)
    assert _child(0, "--language", lang, "--progress-json")[0].returncode == 0
    before = _list()
    got, _seen = _child(12, "--language", lang, "--progress-json", after=after)
    last = json.loads([x for x in got.stdout.splitlines() if not x.startswith("LOOK")][-1])
    assert got.returncode == 0 and last["ran"] is False, (last, got.stderr[-800:])
    assert before and _list() == before


@LANGS
@pytest.mark.parametrize("after", [0, 1])
def test_settings_that_stay_refused_stop_the_run_and_the_list_stands(lang, after):
    h.seed_library(lang)
    _settings(lang)
    assert _child(0, "--language", lang, "--progress-json")[0].returncode == 0
    before = _list()
    os.utime(os.path.join(h.root(), "settings.json"), (1, 1))
    _settings(lang)
    got, _seen = _child(10 ** 6, "--language", lang, "--progress-json", after=after)
    last = json.loads([x for x in got.stdout.splitlines() if not x.startswith("LOOK")][-1])
    assert got.returncode == 1 and last["type"] == "error" and "your settings can't be read" in last["message"], last
    assert before and _list() == before, "never a list made with the default settings"


def test_settings_that_stay_refused_draw_no_report_either():
    h.seed_library("ja")
    _settings("ja")
    got, _seen = _child(10 ** 6, "--static-only", "--progress-json", after=1)
    assert got.returncode == 1 and "your settings can't be read" in got.stdout
    assert not os.path.exists(os.path.join(h.root(), "results", "reading_list_static.html"))


def test_no_settings_file_is_the_defaults_at_once(monkeypatch):
    path = settings_manager.get_settings_path()
    if os.path.exists(path):
        os.remove(path)
    monkeypatch.setattr(settings_manager.time, "sleep", lambda _s: pytest.fail("waited for a file that isn't there"))
    assert analyzer._run_settings()["target_language"] == settings_manager.DEFAULT_SETTINGS["target_language"]


@LANGS
def test_a_damaged_file_reads_as_the_defaults_as_ever(lang):
    with open(os.path.join(h.root(), "settings.json"), "w", encoding="utf-8") as f:
        f.write('{"target_language": "' + lang)
    got, seen = _child(0, "look")
    assert seen[2] == 10, got.stderr[-800:]
    assert analyzer._run_settings()["logic"]["weights"]["high"] == 10, "a damaged file never stops a run"
