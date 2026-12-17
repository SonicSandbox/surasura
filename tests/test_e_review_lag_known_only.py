"""REVIEW-LAG: `journey.known_only` — "only the known words changed since the last Generate" — read on a real Generate's
plan file (RP-2's libraries, ja + zh), as the journey keeper's timer asks it in the window (a child: the root's own
library store and user files).

Why: the keeper holds a Generate owed only to new known words (a review in Anki, the 10-minute limit). A wrong True
would hold a Generate the learner's own change owes (a file added or edited, a word list) — the list wouldn't follow
him; a wrong False only generates as before. So: True for a synced word alone, False for anything more or anything else.
"""
import json
import os
import subprocess
import sys

import pytest

from tests import plan_file_cases as cases

_ASK = r"""
import sys
from app import settings_manager
from app.services import journey
print("KNOWN_ONLY", journey.known_only(settings_manager.load_settings(), sys.argv[1]))
"""

_NEW = {"ja": "寝坊", "zh": "夜市"}


def _known_only(root, language):
    p = subprocess.run([sys.executable, "-c", _ASK, language], cwd=cases.REPO, env=cases.child_env(root),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stdout + p.stderr
    said = [line for line in p.stdout.splitlines() if line.startswith("KNOWN_ONLY ")]
    assert said, p.stdout + p.stderr
    return said[-1].split()[1] == "True"


def _learn(root, language, word):
    """A sync from Anki: one word more in KnownWord.json (its mtime and size move)."""
    path = os.path.join(root, "User Files", language, "KnownWord.json")
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    words = data["words"] if isinstance(data, dict) else data
    words.append({"dictForm": word, "knownStatus": "KNOWN"})
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


_ARGV = r"""
import json, sys
from app import run_args, settings_manager
print("ARGV", json.dumps(run_args.analyzer_args(settings_manager.load_settings(), sys.argv[1], opens=False)[1:]))
"""


def _window_generate(root, language):
    """The case's library Generated as the window's keeper runs it (`run_args.analyzer_args(opens=False)`: the
    arguments `known_only` reads the library against — a run with other arguments is another run, never held)."""
    p = subprocess.run([sys.executable, "-c", _ARGV, language], cwd=cases.REPO, env=cases.child_env(root),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    argv = json.loads([line for line in p.stdout.splitlines() if line.startswith("ARGV ")][-1][5:])
    cases.generate(root, f"rp2-{language}", argv=argv)


@pytest.fixture(scope="module", params=["ja", "zh"])
def generated(request, tmp_path_factory):
    language = request.param
    root = str(tmp_path_factory.mktemp(f"review-lag-known-{language}"))
    cases.build(root, f"rp2-{language}")
    _window_generate(root, language)
    return root, language


def test_known_only_is_true_for_a_synced_word_alone_and_false_once_anything_else_moved(generated):
    root, language = generated
    assert not _known_only(root, language), "just generated: nothing is owed (no part differs)"

    _learn(root, language, _NEW[language])
    assert _known_only(root, language), "a synced word alone: only the known words moved"

    # A library file re-saved beside the sync (its mtime): the learner's change — the Generate goes at once
    data = os.path.join(root, "data", language)
    first = next(os.path.join(d, n) for d, _s, names in sorted(os.walk(data)) for n in sorted(names)
                 if n.endswith((".txt", ".srt")))
    st = os.stat(first)
    os.utime(first, (st.st_atime, st.st_mtime + 60))
    assert not _known_only(root, language), "known words + a file: not the known words alone"
    os.utime(first, (st.st_atime, st.st_mtime))
    assert _known_only(root, language), "the file as the plan read it again: the known words alone"

    # The learner adds a word to his Ignore list too: the word lists moved — a Generate the keeper must not hold
    with open(os.path.join(root, "User Files", language, "IgnoreList.txt"), "a", encoding="utf-8") as f:
        f.write("\n" + ("猫" if language == "ja" else "猫咪") + "\n")
    assert not _known_only(root, language), "known words + a word list: not the known words alone"


def test_known_only_is_false_with_no_plan_file(tmp_path):
    # why: no Generate yet (or its plan gone): it can't be told — never a guess, the Generate goes
    root = str(tmp_path)
    cases.build(root, "rp2-zh")
    assert not _known_only(root, "zh")
