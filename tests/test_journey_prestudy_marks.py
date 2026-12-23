"""FIX-PRESTUDY: an audiobook's part pre-studied in the journey, with words new since its
mark — the learner's way through it, in the app's own page (`journey_template` + `journey_render.build` + `write_page`)
in headless Edge, the door a recording stand-in that answers `state` as `prestudied.door_state` does (the marks, each
one's waiting keys).

1. **The bug** — "the ● marks don't draw while stepping": the dot was drawn only on the rail's row, and the step onto a
   word cleared it in the same draw, so the word on screen never showed one, and with Focus on (the rail faded) or a
   narrow window (no rail) no ● showed anywhere. The word's own card now carries it, kept on that card after the step.
2. **One rule for every way in** (68 a): a part read to its end card is pre-studied (with a filter on too:
   `test_journey_place`, which also holds what is *not* reading); a marked part's end card sends its new words as gone
   through (Connect tops them up), never un-marks.
3. **A second press never un-marks** (68 b): on a marked part it is *⛏ Mine these N* (its dots, all at once); only ⋯'s
   *Un-mark pre-studied* un-marks, with Undo.

What a wrong answer costs a learner: words he pre-studied in the journey never mined, a part he meant to mark left
unmarked, or a press that silently takes his mark away.
"""
import json

import pytest

from app import journey_render as jr
from app.static_html_generator import journey_template
from tests.journey_page_edge import Edge, find_edge
from tests.test_journey_ready import READING, _facts, _NoPitch, _setup

needs_edge = pytest.mark.skipif(not find_edge(), reason="Edge isn't installed")

MARKED_AT = "2026-12-01T00:00:00.000000Z"

# The stand-in door: every call recorded; `state` names part 1 marked with w1 waiting (window.__PRE), as door_state does;
# a mark's write answers as door_route does (on, at, by, undo_id), an undo as door_undo.
FAKE = """window.__calls = []; window.__J_FAKE_DOOR = async (route, body) => {
  window.__calls.push([route, JSON.parse(JSON.stringify(body))]);
  const h = window.__J.page.head;
  if (route === "hello") return { ok: true, version: 1, lang: h.lang, library: h.library, render_stamp: Number(h.stamp),
    routes: ["words/mark", "words/undo", "episode/prestudied", "episode/undo", "line/flag", "settings/set", "episode/seen"] };
  if (route === "state") return { ok: true, at: Date.now(), swaps: [], prestudied: window.__PRE };
  if (route === "episode/seen") return { ok: true, seen: body.keys.length, was_waiting: body.keys.length };
  if (route === "episode/prestudied") {
    if (body.on) window.__PRE[body.id] = { at: "2026-12-19T00:00:00.000000Z", by: body.why };
    else delete window.__PRE[body.id];
    return body.on ? { ok: true, on: true, at: "2026-12-19T00:00:00.000000Z", by: body.why, undo_id: 7 }
                   : { ok: true, on: false, at: null, by: null, undo_id: 8 };
  }
  if (route === "episode/undo") return { ok: true, done: true };
  return { ok: false, kind: "not_yet" };
}; true"""

SETTLE = "new Promise((r) => setTimeout(() => r(true), 350))"


def _key(language, word):
    return [word, READING[language].get(word, "")]


def _page(tmp_path, language):
    """Three parts of an audiobook (the report's kind: 🎧, its stones emerald). Part 1 (item 1) pre-studied at its end
    card, w0 gone through then; w1 joined it since (the Generate that added it wrote it waiting). Parts 2 and 3 not
    marked."""
    rows, plan, w = _setup(language)
    facts = _facts()
    items = {k: dict(v, source_type="audiobook") for k, v in facts.items.items()}
    facts = facts._replace(items=items, works={1: {"id": 1, "title": "夜明けの図書館", "media_type": "audiobook"}},
                           pre={1: (MARKED_AT, "end")},
                           seen={1: (frozenset({tuple(_key(language, w[0]))}), frozenset({tuple(_key(language, w[1]))}))})
    out = jr.build(language, rows, facts=facts, plan=plan, pitch=_NoPitch(), stamp="1765300000000")
    assert out.head["pn"] == {"0": [1]}, "the draw's own answer: part 1's second word waits"
    assert out.head["eps"][0][5] == "audiobook"
    path = str(tmp_path / f"journey-{language}.html")
    jr.write_page(out, journey_template(), path)
    return "file:///" + path.replace("\\", "/"), w


def _open(e, url, language, w):
    """Opened from Surasura: the door on, its state read (part 1 marked, w1 waiting)."""
    assert e.open(url)
    e.evaluate("localStorage.clear(), sessionStorage.clear()")
    assert e.open(url)
    e.evaluate(FAKE)
    pre = {"1": {"at": MARKED_AT, "by": "end", "wait": [_key(language, w[1])]}}
    e.evaluate("window.__PRE = " + json.dumps(pre) + ", true")
    e.evaluate("window.__J.hello().then(() => true)")
    e.evaluate(SETTLE)


def _calls(e, route):
    return json.loads(e.evaluate(f"JSON.stringify(window.__calls.filter((c) => c[0] === '{route}').map((c) => c[1]))"))


def _card_dot(e):
    return e.evaluate("!!document.querySelector('#stage .wrow .wnew')")


def _press(e, key):
    e.evaluate(f"document.dispatchEvent(new KeyboardEvent('keydown', {{ key: '{key}', bubbles: true }})), true")
    e.evaluate(SETTLE)


def _read_to_the_end(e, part):
    """Its last word on screen one full second, then ↓ (J-PLACE: only reading on to the end card marks)."""
    e.evaluate(f"window.__J.go({part}, window.__J.seq({part}).length - 1), true")
    e.evaluate("new Promise((r) => setTimeout(() => r(true), window.__J.D14_MS + 60))")
    _press(e, "ArrowDown")


@needs_edge
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_stepping_onto_a_new_word_of_a_pre_studied_audiobook_part_shows_its_dot_on_the_word_itself(tmp_path, language):
    url, w = _page(tmp_path, language)
    with Edge() as e:
        _open(e, url, language, w)
        e.evaluate("window.__J.go(0, 0), true")           # part 1 opened: w0 on screen (gone through at the mark)
        e.evaluate(SETTLE)
        assert not _card_dot(e), "a word gone through at the mark: no dot on its card"
        e.evaluate("window.__J.toggleFocus(true), true")  # Focus: the rail fades — the dot must not live only there
        _press(e, "ArrowDown")                            # ↓ onto w1, the word that joined since the mark
        assert e.evaluate("window.__J.S.wi") == 1
        assert _card_dot(e), "the word on screen, new since the mark, shows its ● on its own card (the report's bug)"
        assert "New since you pre-studied it" in e.evaluate("document.querySelector('#stage .wnew').dataset.tip")
        e.open_wait("window.__calls.some((c) => c[0] === 'episode/seen')")
        assert _calls(e, "episode/seen") == [{"id": 1, "keys": [_key(language, w[1])]}], "the step went through, once"
        e.evaluate("window.__J.drawWord(), true")         # any redraw of that card (a mark read back, a line picked)
        assert _card_dot(e), "the card keeps its ● after the step: he sees what it was"
        assert not e.evaluate("!!document.querySelector('#rail .rw .pnd')"), "the rail's dot goes with the step, as before"
        assert e.errors() == []


@needs_edge
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_part_read_to_its_end_is_marked_and_a_marked_part_gives_its_new_words(tmp_path, language):
    url, w = _page(tmp_path, language)
    with Edge() as e:
        _open(e, url, language, w)
        _read_to_the_end(e, 1)
        e.open_wait("window.__calls.some((c) => c[0] === 'episode/prestudied')")
        assert _calls(e, "episode/prestudied")[0] == {"id": 2, "on": True, "why": "end",
                                                       "at": _calls(e, "episode/prestudied")[0]["at"]}, \
            "the part read to its end card is marked, as the List view's end does (one rule)"
        assert e.evaluate("window.__J.page.ep(1).pre.on")
        _read_to_the_end(e, 0)                            # part 1, marked, w1 still waiting: its end card
        e.open_wait("window.__calls.some((c) => c[0] === 'episode/seen' && c[1].id === 1)")
        assert [c for c in _calls(e, "episode/seen") if c["id"] == 1] == [{"id": 1, "keys": [_key(language, w[1])]}], \
            "the end card of a marked part takes its new words too (Connect tops them up)"
        assert e.evaluate("window.__J.page.ep(0).pre.on"), "and never un-marks it"
        assert [c["id"] for c in _calls(e, "episode/prestudied")] == [2], "part 1 was marked already: no second mark"
        assert e.evaluate("window.__J.newCount(0)") == 0, "its dots gone: the stone's lit core too"
        assert e.errors() == []


@needs_edge
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_press_on_a_marked_part_mines_its_new_words_and_only_its_menu_un_marks_it_with_undo(tmp_path, language):
    url, w = _page(tmp_path, language)
    with Edge() as e:
        _open(e, url, language, w)
        e.evaluate("window.__J.go(0, 0), true")           # part 1, w0 on screen: w1's dot still waiting
        e.evaluate(SETTLE)
        mine = e.evaluate("(document.querySelector('#rail .rs-head [data-premine=\"0\"]') || {}).textContent || ''")
        assert mine == "⛏ Mine these 1", "the lit stone gets its press beside it: " + mine
        e.evaluate("document.querySelector('#rail [data-premine=\"0\"]').click(), true")
        e.evaluate(SETTLE)
        assert _calls(e, "episode/seen") == [{"id": 1, "keys": [_key(language, w[1])]}], "its dots sent, as stepped onto"
        assert e.evaluate("document.querySelector('#toast span').textContent").startswith("⛏ Mining 1 new word")
        assert not e.evaluate("!!document.querySelector('#rail [data-premine]')"), "pressed: the press goes at once"
        assert not e.evaluate("!!document.querySelector('#rail .rs-head .pnc')"), "and the stone's lit core"
        # a second press on the marked part (its stone): never an un-mark
        e.evaluate("document.querySelector('#rail .rs-head [data-pre=\"0\"]').click(), true")
        e.evaluate(SETTLE)
        assert e.evaluate("window.__J.page.ep(0).pre.on"), "a second press never un-marks"
        assert [c for c in _calls(e, "episode/prestudied") if c["id"] == 1] == []
        assert "⋯ on its end card" in e.evaluate("document.querySelector('#toast span').textContent")
        # the end card's ⋯ → Un-mark: the one way off, its Undo on the toast
        e.evaluate("window.__J.go(0, -1), true")
        e.evaluate(SETTLE)
        assert e.evaluate("document.querySelector('#stage [data-prechip=\"0\"]').textContent").startswith("✧ Pre-studied")
        e.evaluate("document.querySelector('#stage [data-premenu=\"0\"]').click(), true")
        e.evaluate("document.querySelector('[data-unpre=\"0\"]').click(), true")
        e.evaluate(SETTLE)
        assert not e.evaluate("window.__J.page.ep(0).pre.on")
        off = [c for c in _calls(e, "episode/prestudied") if c["id"] == 1]
        assert len(off) == 1 and off[0]["on"] is False and off[0]["why"] == "press", off
        assert e.evaluate("document.querySelector('#toast span').textContent").startswith("Un-marked")
        e.evaluate("window.__J.drawWord(), true")         # its end card drawn again: an un-mark from ⋯ stays as it is
        e.evaluate(SETTLE)
        assert not e.evaluate("window.__J.page.ep(0).pre.on")
        e.evaluate("document.querySelector('#toast button').click(), true")
        e.evaluate(SETTLE)
        assert e.evaluate("window.__J.page.ep(0).pre.on"), "Undo puts the mark back"
        assert e.errors() == []
