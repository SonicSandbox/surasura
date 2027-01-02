"""SAYS-SO: on the journey page a toast's *Undo* always answers — made already, changed since, or taken back — and a
line's *!* has one head that is true (*No card yet* never over a reason that names the card, never of a word with one).

What a wrong answer costs: a press that does nothing the learner can see. Headless Edge on the fixture's page (real ja
and zh lines), its door standing in; the door's own half is tests/connect/test_says_so.py.
"""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_own_pick import edge, fx, needs_edge, _js  # noqa: E402,F401


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_undo_always_answers_and_the_mark_has_one_true_head(edge, tmp_path, lang):  # noqa: F811
    path = os.path.join(str(tmp_path), f"says-{lang}.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(lang, 40), extra_js=_js("journey_page_says_so.js")))
    assert edge.open("file:///" + path.replace("\\", "/"), seconds=30), edge.errors()
    got = edge.evaluate("window.__says()")
    assert not edge.errors(), edge.errors()
    assert got["n"] > 10 and not got["miss"], json.dumps(got, ensure_ascii=False, indent=1)
