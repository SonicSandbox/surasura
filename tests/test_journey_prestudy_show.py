"""PRESTUDY-SHOW, the page (the app's own, in headless Edge, with a stand-in door that keeps state): he reaches the end
card, its cards are being made, then they are — the count, when Anki shows them, how many wait, each word's reason one
press away — without the card's block moving, and the word's own mark says the same. Surasura closed: no line at all."""
import json

import pytest

from app import journey_render as jr
from app.static_html_generator import journey_template
from tests.journey_page_edge import Edge, find_edge
from tests.test_journey_ready import _facts, _NoPitch, _setup

pytestmark = pytest.mark.skipif(not find_edge(), reason="Edge isn't installed")

FAKE = """window.__asks = 0; window.__made = false; window.__J_FAKE_DOOR = async (route, body) => {
  const h = window.__J.page.head;
  if (route === "hello") return { ok: true, version: 1, lang: h.lang, library: h.library, render_stamp: Number(h.stamp),
    routes: ["words/mark", "words/undo", "episode/prestudied", "episode/undo", "episode/seen", "episode/cards"] };
  if (route === "state") return { ok: true, at: Date.now(), swaps: [] };
  if (route === "episode/prestudied") window.__pre = body.on;
  if (route === "episode/prestudied") return { ok: true, on: body.on, by: body.why, at: "2026-12-21", undo_id: 1 };
  if (route === "episode/seen") return { ok: true, seen: body.keys.length, was_waiting: 0 };
  if (route !== "episode/cards") return { ok: false, kind: "not_yet" };
  window.__asks++; window.__sent = body;
  if (window.__busy) return { ok: false, kind: "busy", error: "busy" };
  await new Promise((r) => setTimeout(r, 150));
  if (!window.__made) return { ok: true, cards: {}, queue: null, other: {}, left: {}, waits: [], again: [], off: !!window.__off,
    wait: window.__pre ? "Making its cards" : "Waiting until you pre-study it", coming: true, open: !!window.__pre && !window.__off };   // (no timer of its own until marked: only the mark asks again)
  return { ok: true, cards: { [body.words[0]]: 3 }, queue: { limit: 25, ahead: 50 }, other: {},
    left: { [body.words[1]]: "no easy sentence yet: each of its lines holds <another> new word" },
    waits: window.__dead ? [] : [body.words[1]], again: window.__dead ? [] : [body.words[1]], wait: "x", coming: false, open: false, off: false };
}; true"""
BOX = "document.querySelector('#stage [data-ec]')"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_end_card_says_what_became_of_its_cards(tmp_path, language):
    rows, plan, w = _setup(language)
    out = jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch(), stamp="1765300000000")
    path = str(tmp_path / f"journey-{language}.html")
    jr.write_page(out, journey_template(), path)
    with Edge() as e:
        def text():
            return e.evaluate(f"{BOX} ? {BOX}.innerText : null")
        assert e.open("file:///" + path.replace("\\", "/"))
        e.evaluate("localStorage.clear(), sessionStorage.clear()")
        e.evaluate("window.__J.go(0, 2), true")                   # the end card, by hand: nothing known, nothing said
        assert text() is None
        e.evaluate(FAKE)
        e.evaluate("window.__J.hello(), true")
        e.open_wait(BOX)
        top = f"{BOX}.nextElementSibling.getBoundingClientRect().top"
        before = e.evaluate(top)                                 # asked, not answered: its room is there already
        e.open_wait(f"{BOX}.querySelector('.w')")
        assert "0 cards made" in text() and "2 waiting" in text() and e.evaluate(top) == before
        assert e.evaluate("window.__sent.words") == w[:2] and e.evaluate("window.__sent.id") == 1
        e.evaluate(f"{BOX}.querySelector('.w').click(), true")
        assert "Waiting until you pre-study it" in text()
        e.evaluate("window.__J.prestudied(0, 'press'), true")     # marked here: the reason is asked anew, never the old one for seconds
        e.open_wait(f"{BOX}.innerText.includes('Making its cards')", 3)
        e.evaluate(f"{BOX}.querySelector('.w').click(), true")
        e.evaluate("window.__made = true")                        # made meanwhile: the page asks again by itself
        e.open_wait(f"{BOX}.innerText.includes('1 card made')")
        assert "in about 3 days · 50 before it" in text() and "1 waiting" in text() and e.evaluate(top) == before
        assert "25 new cards a day" in e.evaluate(f"window.__J.tipText({BOX}.querySelector('[data-tip]'))")
        assert w[1] not in text()
        at = e.evaluate(f"{BOX}.querySelector('.w').getBoundingClientRect().top")
        e.evaluate(f"{BOX}.querySelector('.w').click(), true")   # one press: the word and its reason, the button where it was
        assert w[1] in text() and "<another>" in text() and w[0] not in text()
        assert "↻ Looked at again by itself" in text()            # said once, under the words it is true of
        assert e.evaluate(f"{BOX}.querySelector('.w').getBoundingClientRect().top") == at
        e.evaluate(f"{BOX}.querySelector('.w').click(), true")
        assert w[1] not in text() and e.evaluate(top) == before
        e.evaluate("window.__J.go(0, 1), true")                   # the word itself: the same reason on its mark
        tips = json.loads(e.evaluate("JSON.stringify([...document.querySelectorAll('#stage .li.anki')].map((x) => window.__J.tipText(x)))"))
        assert any("No card yet: no easy sentence" in t for t in tips), tips
        asks = e.evaluate("window.__asks")
        e.evaluate("window.__J.go(0, 2), true")                   # back within seconds: no second ask
        assert "1 card made" in text() and e.evaluate("window.__asks") == asks
        e.evaluate("window.__J.go(0, 1), window.__J.markWord('known'), true")     # known now: it waits for no card
        assert "1 card made" in text() and "waiting" not in text()
        assert not e.errors()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_word_nothing_will_make_a_card_for_never_reads_as_waiting(tmp_path, language):
    # why: "waiting" is a promise; and with cards made for you off, no card was ever to come: the end card says nothing of it
    rows, plan, w = _setup(language)
    out = jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch(), stamp="1765300000000")
    path = str(tmp_path / f"journey-{language}.html")
    jr.write_page(out, journey_template(), path)
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"))
        e.evaluate("localStorage.clear(), sessionStorage.clear()")
        e.evaluate(FAKE + "; window.__made = window.__dead = true; window.__J.go(0, 2), true")
        e.evaluate("window.__J.hello(), true")
        e.open_wait(f"{BOX} && {BOX}.querySelector('.w')")
        text = e.evaluate(f"{BOX}.innerText")
        assert "1 without a card" in text and "waiting" not in text
        e.evaluate(f"{BOX}.querySelector('.w').click(), true")
        assert "↻" not in e.evaluate(f"{BOX}.innerText")
        e.evaluate("window.__J.go(0, 1), true")
        tips = json.loads(e.evaluate("JSON.stringify([...document.querySelectorAll('#stage .li.anki')].map((x) => window.__J.tipText(x)))"))
        assert any("No card: no easy sentence" in t for t in tips), tips
        assert not e.errors()


def test_with_cards_made_for_you_off_the_end_card_says_nothing_of_cards(tmp_path):
    # why: most learners who never turned it on would read "0 cards made · 11 waiting" at every end card
    rows, plan, _w = _setup("ja")
    path = str(tmp_path / "journey-ja.html")
    jr.write_page(jr.build("ja", rows, facts=_facts(), plan=plan, pitch=_NoPitch(), stamp="1765300000000"),
                  journey_template(), path)
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"))
        e.evaluate("localStorage.clear(), sessionStorage.clear()")
        e.evaluate(FAKE + "; window.__off = true; window.__J.go(0, 2), true")
        e.evaluate("window.__J.hello(), true")
        e.open_wait("window.__asks > 0")
        assert e.open_wait(f"!{BOX}", 3)
        assert not e.errors()


def test_a_busy_first_answer_keeps_its_room_and_is_asked_again(tmp_path):
    # why: Connect writing as he reaches the end card is the usual moment; the block went blank and stayed so
    rows, plan, _w = _setup("ja")
    path = str(tmp_path / "journey-ja.html")
    jr.write_page(jr.build("ja", rows, facts=_facts(), plan=plan, pitch=_NoPitch(), stamp="1765300000000"),
                  journey_template(), path)
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"))
        e.evaluate("localStorage.clear(), sessionStorage.clear()")
        e.evaluate(FAKE + "; window.__busy = window.__made = true; window.__J.go(0, 2), true")
        e.evaluate("window.__J.hello(), true")
        assert e.open_wait("window.__asks > 0")
        assert e.evaluate(f"{BOX}.innerText").strip() == "★ …"
        e.evaluate("window.__busy = false, true")
        assert e.open_wait(f"{BOX}.innerText.includes('1 card made')", 12)
        assert not e.errors()


SAID = """(() => { const [one, two] = document.querySelectorAll('#stage [data-ec] .l'); return one.innerText.replace(/\\s+/g, ' ').trim(); })()"""


@pytest.mark.parametrize("language, words", [("ja", ["腰かける", "台座", "胴体"]), ("zh", ["味道", "老板", "小吃"])])
def test_the_end_card_says_how_many_of_its_cards_are_left_to_study_and_when_those_come(tmp_path, language, words):
    # why: "11 cards made · in about 3 days · 57 before them", ten of the 11 learned: only the one left comes then
    rows, plan, w = _setup(language)
    path = str(tmp_path / f"journey-{language}.html")
    jr.write_page(jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch(), stamp="1765300000000"),
                  journey_template(), path)
    a, b, c = words
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"))
        e.evaluate("localStorage.clear(), sessionStorage.clear()")
        e.evaluate(FAKE.replace('if (route !== "episode/cards")', 'if (route === "episode/cards" && window.__answer) return { ok: true, '
                   'other: {}, left: {}, waits: [], again: [], wait: "x", coming: false, open: false, off: false, ...window.__answer };\n'
                   '  if (route !== "episode/cards")'))

        def said(cards, learned, queue):
            answer = json.dumps({"cards": cards, "learned": learned, "queue": queue})
            e.evaluate(f"window.__answer = {answer}, window.__J.go(0, 1), window.__J.EC.clear(), window.__J.go(0, 2), true")
            assert e.open_wait(f"{BOX} && !{BOX}.innerText.includes('…')")
            return e.evaluate(SAID)
        e.evaluate("window.__J.hello(), true")
        e.open_wait("window.__J.D.state === 'on'")
        q = {"limit": 25, "ahead": 57}
        assert said({a: None, b: None, c: 3}, [a, b], q) == "★ 3 cards made 1 left to study · in about 3 days · 57 before it"
        assert said({a: None, b: 2, c: 3}, [a], q) == "★ 3 cards made 2 left to study · the next in about 2 days · 57 before it"
        assert "The last in about 3 days" in e.evaluate(f"window.__J.tipText({BOX}.querySelector('[data-tip]'))")
        assert said({a: 3, b: 3, c: 3}, [], q) == "★ 3 cards made 3 left to study · in about 3 days · 57 before them"
        assert said({a: None, b: None, c: 3}, [], q) == ("★ 3 cards made 3 left to study · the next in about 3 days · "
                                                         "57 before it")             # the others are begun already
        assert "The last" not in e.evaluate(f"window.__J.tipText({BOX}.querySelector('[data-tip]'))")
        assert said({a: None, b: None, c: None}, [a], None) == "★ 3 cards made 2 left to study"
        assert said({a: None, b: None, c: None}, [a, b, c], None) == "★ 3 cards made ✓ all learned"
        assert said({a: None}, [a], None) == "★ 1 card made ✓ learned"
        assert said({a: None, b: None, c: None}, [a], {"limit": 0, "ahead": 0}) == (
            "★ 3 cards made 2 left to study · Anki’s limit is 0 new cards a day")
        # the known words not read: nothing said of them, and no day said of a card it isn't true of
        assert said({a: None, b: None, c: 3}, None, q) == "★ 3 cards made the next in about 3 days · 57 before it"
        assert said({a: None, b: None, c: None}, None, None) == "★ 3 cards made"
        # marked ✓ on the page a moment ago: learned at once, and the count before the first of the rest isn't known
        e.evaluate("window.__J.go(0, 0), window.__J.markWord('known'), true")
        assert said({w[0]: 1, b: 3}, [], {"limit": 25, "ahead": 2}) == "★ 2 cards made 1 left to study · in about 3 days"
        assert not e.errors()


HIDE = """Object.defineProperty(document, "visibilityState", { get: () => "hidden", configurable: true }), true"""
SHOW = """delete document.visibilityState, document.dispatchEvent(new Event("visibilitychange")), true"""


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_tab_left_while_its_cards_are_made_asks_nothing_and_is_right_when_come_back_to(tmp_path, language):
    # why: he leaves the end card for another window while its cards are made: a page no one sees asks nothing, and the
    # count he comes back to is now's, never the one he left
    rows, plan, w = _setup(language)
    path = str(tmp_path / f"journey-{language}.html")
    jr.write_page(jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch(), stamp="1765300000000"),
                  journey_template(), path)
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"))
        e.evaluate("localStorage.clear(), sessionStorage.clear()")
        e.evaluate(FAKE + "; window.__pre = true; window.__J.go(0, 2), true")
        e.evaluate("window.__J.hello(), true")
        assert e.open_wait(f"{BOX} && {BOX}.innerText.includes('2 waiting')")
        e.evaluate(HIDE)
        e.evaluate("window.__made = true")
        asks = e.evaluate("window.__asks")
        e.evaluate("new Promise((r) => setTimeout(() => r(true), 5500))")      # past its next ask (EC_SOON, 4 s)
        assert e.evaluate("window.__asks") == asks, "asked while nobody looks"
        assert e.evaluate("window.__J.EC.get(0).next") == 8000, "each ask later than the one before"
        e.evaluate("window.__J.EC.get(0).at -= 60000, true")                   # (a minute away)
        e.evaluate(SHOW)
        assert e.open_wait(f"{BOX}.innerText.includes('1 card made')", 8)
        assert "1 waiting" in e.evaluate(f"{BOX}.innerText")
        asks = e.evaluate("window.__asks")
        e.evaluate("window.__J.go(0, 1), window.__J.EC.get(0).at -= 60000, true")      # off the end card: nothing asked there
        e.evaluate(SHOW)
        e.evaluate("new Promise((r) => setTimeout(() => r(true), 800))")
        assert e.evaluate("window.__asks") == asks and not e.errors()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_count_of_an_episode_not_in_line_yet_becomes_its_cards_by_itself(tmp_path, language):
    # why: reaching the end card marks it, Connect queues it seconds later. The first answer is "not in line yet"; its cards
    # came and the card went on saying 0 made. Made, the line says how many are left to study, and nothing more is asked
    rows, plan, w = _setup(language)
    path = str(tmp_path / f"journey-{language}.html")
    jr.write_page(jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch(), stamp="1765300000000"),
                  journey_template(), path)
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"))
        e.evaluate("localStorage.clear(), sessionStorage.clear()")
        e.evaluate(FAKE.replace('if (route !== "episode/cards")', 'if (route === "episode/cards") { window.__asks++; return { ok: true, '
                   'queue: null, other: {}, left: {}, waits: [], again: [], off: false, ...window.__answer }; }\n  if (route !== "episode/cards")'))
        e.evaluate('window.__answer = { cards: {}, learned: null, wait: "not in line for its cards yet", coming: true, open: true }, '
                   "window.__J.go(0, 2), true")
        e.evaluate("window.__J.hello(), true")
        assert e.open_wait(f"{BOX} && {BOX}.innerText.includes('2 waiting')") and "0 cards made" in e.evaluate(SAID)
        made = json.dumps({"cards": {w[0]: None, w[1]: None}, "learned": [w[0]], "wait": "x", "coming": False, "open": False})
        e.evaluate(f"window.__answer = {made}, true")
        assert e.open_wait(f"{BOX}.innerText.includes('2 cards made')", 12)
        assert e.evaluate(SAID) == "★ 2 cards made 1 left to study" and "waiting" not in e.evaluate(f"{BOX}.innerText")
        asks = e.evaluate("window.__asks")
        e.evaluate("new Promise((r) => setTimeout(() => r(true), 5000))")      # past EC_SOON
        assert e.evaluate("window.__asks") == asks and not e.errors()
