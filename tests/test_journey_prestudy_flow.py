"""PRESTUDY-NEW, the whole flow the learner's way (3.0.27; lane rule: a flow a learner walks through is driven whole):
he pre-studied an episode, a Generate added a word to it, the journey shows that word with a dot and the episode's
stone with the sign; he steps onto it with Surasura closed (the step waits in the page's queue), closes and reopens the
page (no dot again), opens it from Surasura (the step goes through the door as `episode/seen`), and the next Generate's
draw — reading the key the page sent — has nothing left waiting: the sign is gone.

The page is the app's own (`journey_template` + `journey_render.build` + `write_page`) in headless Edge; the door is a
recording stand-in the test plugs in (`__J_FAKE_DOOR`), and the key it hears goes back into the draw's facts as the
store's `add_seen` would keep it. The key round trip ja + zh is the point (SPEC § 6, check (b)): a key the page builds
differently from the list's would leave the word waiting for ever.

What a wrong answer would cost a learner: a dot that never goes, a step lost when Surasura was closed, a word Connect
holds for ever because the page sent the wrong key.
"""
import json
import os

import pytest

from app import journey_render as jr
from app.static_html_generator import journey_template
from tests.journey_page_edge import Edge, find_edge
from tests.test_journey_ready import READING, _facts, _NoPitch, _setup

needs_edge = pytest.mark.skipif(not find_edge(), reason="Edge isn't installed")

# the stand-in door: every call recorded, each answered as Surasura would (hello names the routes, state the marks)
FAKE = """window.__calls = []; window.__J_FAKE_DOOR = async (route, body) => {
  window.__calls.push([route, JSON.parse(JSON.stringify(body))]);
  const h = window.__J.page.head;
  if (route === "hello") return { ok: true, version: 1, lang: h.lang, library: h.library, render_stamp: Number(h.stamp),
    routes: ["words/mark", "words/undo", "episode/prestudied", "episode/undo", "line/flag", "settings/set", "episode/seen"] };
  if (route === "state") return { ok: true, at: Date.now(), swaps: [] };
  if (route === "episode/seen") return { ok: true, seen: body.keys.length, was_waiting: body.keys.length };
  return { ok: false, kind: "not_yet" };
}; true"""


def _key(language, word):
    return [word, READING[language].get(word, "")]


def _draw(language, seen):
    rows, plan, w = _setup(language)
    facts = _facts()._replace(pre={1: ("2026-12-01", "press")}, seen=seen)
    return jr.build(language, rows, facts=facts, plan=plan, pitch=_NoPitch(), stamp="1765300000000"), w


def _dots(e):
    return e.evaluate("JSON.stringify([...document.querySelectorAll('#rail .rw')].filter((el) => el.querySelector('.pnd')).map((el) => el.querySelector('.t').textContent))")


@needs_edge
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_word_joining_a_pre_studied_episode_is_dotted_stepped_onto_closed_and_gone_at_the_next_generate(tmp_path, language):
    # ep01 (item 1) pre-studied with w0 gone through; w1 joined since (the Generate that added it wrote it waiting)
    w = _setup(language)[2]
    seen = {1: (frozenset({tuple(_key(language, w[0]))}), frozenset({tuple(_key(language, w[1]))}))}
    out, w = _draw(language, seen)
    assert out.head["pn"] == {"0": [1]}
    path = str(tmp_path / f"journey-{language}.html")
    jr.write_page(out, journey_template(), path)
    url = "file:///" + path.replace("\\", "/")
    with Edge() as e:
        assert e.open(url)
        e.evaluate("localStorage.clear(), sessionStorage.clear()")
        assert e.open(url)                                # opened by hand: no door, every press waits (⧗)
        e.evaluate("window.__J.go(0, 0), true")           # ep01's w0 (gone through at the mark): its words in the rail
        e.open_wait("document.querySelectorAll('#rail .rw').length === 2")
        assert json.loads(_dots(e)) == [w[1]], "a dot before the word that joined, none before the one gone through"
        assert e.evaluate("!!document.querySelector('.rs-head [data-stone=\"0\"] .pnc')"), "the stone's sign"
        assert "1 new word since you pre-studied it" in e.evaluate("window.__J.tipText(document.querySelector('.rs-head [data-stone=\"0\"]'))")
        e.evaluate("window.__J.go(0, 0), true")           # w0: no dot, nothing sent
        e.evaluate("window.__J.go(0, 1), true")           # w1, shown: the step
        e.open_wait("!document.querySelector('#rail .rw .pnd')")
        queued = json.loads(e.evaluate("JSON.stringify(window.__J.QUEUE().filter((q) => q.route === 'episode/seen').map((q) => q.body))"))
        assert queued == [{"id": 1, "keys": [_key(language, w[1])]}], "Surasura closed: the step waits in the queue, once"
        e.evaluate("new Promise((r) => setTimeout(() => r(true), 400))")   # the view's write (its 300 ms wait)
        assert e.open(url)                                # closed and opened again, still by hand
        e.evaluate("window.__J.go(0, -1), true")
        e.open_wait("document.querySelectorAll('#rail .rw').length === 2")
        assert json.loads(_dots(e)) == [] and not e.evaluate("!!document.querySelector('.rs-head [data-stone=\"0\"] .pnc')"), \
            "reopened: the step is kept (the view's steps, the waiting queue): no dot, no sign"
        e.evaluate(FAKE)
        e.evaluate("window.__J.hello().then(() => true)")   # opened from Surasura: the queue goes through the door
        e.open_wait("window.__calls.some((c) => c[0] === 'episode/seen') && !window.__J.QUEUE().length")
        calls = json.loads(e.evaluate("JSON.stringify(window.__calls.filter((c) => c[0] === 'episode/seen'))"))
        assert e.errors() == []
    assert len(calls) == 1 and calls[0][1]["id"] == 1 and calls[0][1]["keys"] == [_key(language, w[1])]
    # the store keeps the key the page sent (`add_seen`: seen, no longer waiting); the next Generate's draw reads it
    sent = {tuple(k) for k in calls[0][1]["keys"]}
    now = {1: (seen[1][0] | sent, seen[1][1] - sent)}
    again, _w = _draw(language, now)
    assert "pn" not in again.head, "the key the page sent is the list's own: nothing waits, the sign is gone"
    assert again.prestudy is None, "and the draw writes nothing more"
