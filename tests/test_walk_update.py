"""An update of the last walk (app/walk_update.py; behind SURASURA_WALK_UPDATE, off) gives what a full Generate gives.

You needn't know the update to change a word rule: it asks the walk itself. If this test goes red after a change of
yours, a word's place in a line now hangs on something the walk's `_answer` (analyzer.main) doesn't say — put it there.

Real Japanese (the every-word library, tests/plan_file_cases.py); the words learned and un-learned are picked at
random, a fixed seed a case; each step's results/ file by file against a full run from the very same files."""
import json
import os
import random

import pytest

from app import analyzer, walk_update
from tests import plan_file_cases as cases
from tests.test_plan_file import _run_in_process

KNOWN_AT = 1_790_000_000


def _generate(root, floor, known, step, update, capsys, monkeypatch):
    path = os.path.join(root, "User Files", "ja", "KnownWord.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": w, "knownStatus": "KNOWN", "hasCard": 0} for w in known]}, f,
                  ensure_ascii=False)
    os.utime(path, (KNOWN_AT + step, KNOWN_AT + step))
    monkeypatch.setenv("SURASURA_FORCE_RUN", "1")
    (monkeypatch.setenv if update else monkeypatch.delenv)("SURASURA_WALK_UPDATE", *(["1"] if update else [False]))
    capsys.readouterr()
    _run_in_process(root, "every-ja", ["--min-freq", str(floor)])
    said = capsys.readouterr().out
    results, out = os.path.join(root, "results"), {}
    for name in sorted(os.listdir(results)):
        if name != walk_update.KEPT_FILE and os.path.isfile(os.path.join(results, name)):
            with open(os.path.join(results, name), "rb") as f:
                out[name] = cases.normalised(root, name, f.read())
            if name == "word_stats.json":       # (a word's sources are a set: in no order of theirs)
                out[name] = {k: dict(v, sources=sorted(v["sources"])) for k, v in json.loads(out[name]).items()}
            elif name == "file_words.json":     # (its files stand in that order)
                out[name] = json.loads(out[name])
    return out, said


def _steps(root, floor, seed, steps, capsys, monkeypatch):
    """(updates made, the files that differ at any step) over random words learned and un-learned."""
    monkeypatch.setattr(walk_update, "MOST", 99)        # (a small library: any word is on much of it)
    rnd, known, updated, differ = random.Random(seed), [], 0, set()
    _generate(root, floor, known, 0, True, capsys, monkeypatch)
    with open(os.path.join(root, "results", "library_frequency.json"), encoding="utf-8") as f:
        words = sorted({key.rsplit("|", 1)[0] for key in json.load(f)["words"]})
    for step in range(1, steps + 1):
        known = [w for w in known if rnd.random() < 0.8] + rnd.sample(words, rnd.choice((1, 5, 25)))
        got, said = _generate(root, floor, known, step, True, capsys, monkeypatch)
        full, _said = _generate(root, floor, known, step, False, capsys, monkeypatch)
        updated += "Walk updated." in said
        differ |= {name for name in got.keys() | full.keys() if got.get(name) != full.get(name)}
    return updated, differ


@pytest.mark.parametrize("floor, seed", [(1, 1), (2, 2), (4, 3)])
def test_an_update_is_the_full_walk_whatever_words_were_learned(floor, seed, capsys, monkeypatch):
    root = os.environ["SURASURA_TEST_ROOT"]
    cases.build(root, "every-ja")
    updated, differ = _steps(root, floor, seed, 6, capsys, monkeypatch)
    assert not differ
    assert updated >= 5, "the updates were made, not the full walk in their place"


def test_a_rule_that_reads_another_word_unsaid_is_caught(capsys, monkeypatch):
    # Why: the one way an update could be silently wrong. A made-up rule: with 20 or more words known, a one-kanji word is
    # a piece of something else everywhere — asked of the line, never told by the word's answer. The test above must see it.
    root = os.environ["SURASURA_TEST_ROOT"]
    cases.build(root, "every-ja")
    real = analyzer.bound_uses
    known = os.path.join(root, "User Files", "ja", "KnownWord.json")

    def bound_uses(text, tokens, only=None):
        many = only is not None and os.path.getsize(known) > 1500
        return list(only) if many else real(text, tokens, only=only)
    monkeypatch.setattr(analyzer, "bound_uses", bound_uses)
    _updated, differ = _steps(root, 1, 1, 6, capsys, monkeypatch)
    assert "word_stats.json" in differ


def test_a_kept_walk_that_is_damaged_or_anothers_is_never_read(capsys, monkeypatch):
    root = os.environ["SURASURA_TEST_ROOT"]
    cases.build(root, "every-ja")
    full, said = _generate(root, 2, [], 0, True, capsys, monkeypatch)
    assert "Walk in full: none kept." in said
    path = os.path.join(root, "results", walk_update.KEPT_FILE)
    with open(path, "rb") as f:
        raw = f.read()
    for held, why in ((raw[:-9] + b"\0" * 9, "damaged"), (raw[:40], "damaged"), (b"", "damaged")):
        with open(path, "wb") as f:
            f.write(held)
        got, said = _generate(root, 2, [], 0, True, capsys, monkeypatch)
        assert why in said and got == full
    assert "settings changed" in _generate(root, 3, [], 0, True, capsys, monkeypatch)[1]    # (another cut-off)
