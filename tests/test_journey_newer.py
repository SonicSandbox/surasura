"""An open journey says when a newer one is there, and only the learner's press brings it in (JOURNEY-NEWER).

The journey stays open in a tab for days; a Generate puts a new page in the old one's place. Coming back to the tab asks
Surasura what it asked before, and the answer now carries when the page in place was drawn.

What a wrong answer would cost a learner: new episodes that never come; a page that loads itself while they read; a line
that is there for another language's journey, or never goes; or a press on it that loses the mark, the picked sentence or
the Undo they had just made. Every press here is a real one, through DevTools; real words, ja and zh.
"""
import copy
import json
import os
import re
import threading
import time
from urllib.parse import quote

import pytest

from app import journey_render as jr
from app import library_store as ls
from app import locks, path_utils
from app import static_html_generator as gen
from app.services import journey_door, word_marks
from tests import journey_page_fixture as fx
from tests.journey_page_edge import Edge
from tests.test_journey_cutover import _generate, _head, _page
from tests.test_journey_queue_lands import Journey, _drawn, _fresh, _until, needs_edge  # noqa: F401 (_fresh: autouse)
from tests.test_journey_render_shape import _NoPitch, _rows, _stats
from tests.test_library_store_support import LANGUAGES

OTHER = {"ja": "zh", "zh": "ja"}
T1, T2, T3 = 1765300000000, 1765300600000, 1765301200000


# --- what Surasura answers ---------------------------------------------------------------------------------------- #

@pytest.fixture
def results(tmp_path, monkeypatch):
    folder = tmp_path / "results"
    folder.mkdir()
    monkeypatch.setattr(gen, "get_user_file", lambda name: str(folder))
    monkeypatch.setattr(jr, "_STAMP", None)
    return folder / gen.REPORT_NAME


def _data(language, stamp, store="本棚-1"):
    out = jr.build(language, _rows(language, 3), _stats(3), pitch=_NoPitch(), stamp=stamp)
    out.head["store"] = store
    return out


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_stamp_is_the_page_in_places_own_and_only_for_its_language_and_library(language, results):
    assert jr.render_stamp(language, "本棚-1") is None, "no journey yet"
    jr.write_page(_data(language, T1), gen.journey_template(), str(results))
    assert jr.render_stamp(language, "本棚-1") == T1
    assert jr.render_stamp(OTHER[language], "本棚-1") is None
    assert jr.render_stamp(language, "another") is None and jr.render_stamp(language, None) is None
    jr.write_page(_data(OTHER[language], T2), gen.journey_template(), str(results))      # the other language's Generate
    assert jr.render_stamp(language, "本棚-1") is None and jr.render_stamp(OTHER[language], "本棚-1") == T2
    jr.write_page(_data(language, T3, store=""), gen.journey_template(), str(results))   # no library store at all
    assert jr.render_stamp(language, None) == T3 and jr.render_stamp(language, "本棚-1") is None
    results.unlink()
    assert jr.render_stamp(language, None) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_draw_that_failed_leaves_the_stamp_of_the_page_still_there(language, results, monkeypatch):
    jr.write_page(_data(language, T1), gen.journey_template(), str(results))
    with pytest.raises(ValueError):
        jr.write_page(_data(language, T2), "<html>no place for the data</html>", str(results))
    broken = _data(language, T2)
    monkeypatch.setattr(jr, "elements", lambda out: iter([f'<script type="application/json" id="j-head">{jr._json(out.head)}</script>\n', None]))
    with pytest.raises(TypeError):                          # (stopped half way: its temp file holds the newer head)
        jr.write_page(broken, gen.journey_template(), str(results))
    assert jr.render_stamp(language, "本棚-1") == T1


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_page_that_doesnt_say_gives_no_stamp(language, results):
    jr.write_page(_data(language, T1), gen.journey_template(), str(results))
    html = results.read_text(encoding="utf-8")
    for was, now in (('"store":"本棚-1",', ""), ('"v":1,', '"v":2,'), (f'"stamp":"{T1}"', '"stamp":"soon"'),
                     ('"minor":3', '"minor":0'), ('id="j-head"', 'id="old-page"')):
        assert html.count(was) >= 1
        results.write_text(html.replace(was, now, 1), encoding="utf-8")
        assert jr.render_stamp(language, "本棚-1") is None, was
    results.write_text("", encoding="utf-8")
    assert jr.render_stamp(language, "本棚-1") is None


def test_the_page_is_read_once_and_never_while_one_is_put_in_place(results, monkeypatch):
    # Windows refuses to replace a file somebody reads: a look at the wrong moment would fail the Generate's own page
    monkeypatch.setattr(jr, "STAMP_WAIT_S", 0.05)
    jr.write_page(_data("ja", T1), gen.journey_template(), str(results))
    held, go = threading.Event(), threading.Event()

    def generate():
        with locks.take(gen.PAGE_LOCK, "Generate"):
            held.set()
            go.wait(20)
    t = threading.Thread(target=generate)
    t.start()
    assert held.wait(20)
    try:
        assert jr.render_stamp("ja", "本棚-1") is None, "a page just put there, its lock still held: the next look says"
    finally:
        go.set(), t.join()
    assert jr.render_stamp("ja", "本棚-1") == T1
    monkeypatch.setattr(locks, "take", lambda *a, **k: pytest.fail("read again with nothing new there"))
    assert jr.render_stamp("ja", "本棚-1") == T1 and jr.render_stamp("zh", "本棚-1") is None


# --- the page ------------------------------------------------------------------------------------------------------ #

# A stand-in Surasura that lives on over a reload, as the real one does: what it holds is in the tab's own storage.
DOOR = """window.__calls = JSON.parse(sessionStorage.getItem("__calls") || "[]");
const APP = JSON.parse(sessionStorage.getItem("__app") || '{"stamp":null,"lib":null,"at":0,"marks":{},"pre":{},"flags":[],"set":{},"swaps":[],"undo":[]}');
window.__app = (o) => { Object.assign(APP, o || {}); sessionStorage.setItem("__app", JSON.stringify(APP)); return APP; };
window.__J_FAKE_DOOR = async (route, b) => {
  window.__calls.push([route, JSON.parse(JSON.stringify(b))]); sessionStorage.setItem("__calls", JSON.stringify(window.__calls));
  if (APP.shut) return { ok: false, offline: true, why: "closed" };
  const did = (fn) => { APP.undo.push(JSON.stringify([APP.marks, APP.pre])); fn(); window.__app({ at: Date.now() }); return { undo_id: APP.undo.length - 1 }; };
  const undone = () => { [APP.marks, APP.pre] = JSON.parse(APP.undo[b.undo_id]); window.__app({ at: Date.now() }); return { ok: true, done: 1 }; };
  if (route === "hello") return { ok: true, v: 1, library: APP.lib, render_stamp: APP.stamp, routes: ["words/mark", "words/undo", "episode/prestudied", "episode/undo", "line/flag", "settings/set", "swap/queue", "card/make", "line/choose"] };
  if (route === "state") return Object.assign({ ok: true, at: Date.now(), swaps: APP.swaps, chosen: [] }, b.since == null || APP.at > b.since ? { marks: APP.marks, prestudied: APP.pre, flags: { flagged: APP.flags.map((l) => [l]) }, settings: APP.set } : {});
  if (route === "words/mark") return Object.assign({ ok: true, done: b.marks.length, stale: [] }, did(() => { for (const m of b.marks) if (m.mark) APP.marks[m.word] = m.mark; else delete APP.marks[m.word]; }));
  if (route === "episode/prestudied") return Object.assign({ ok: true, on: b.on, at: Date.now(), by: b.why }, did(() => { if (b.on) APP.pre[b.id] = { at: Date.now(), by: b.why }; else delete APP.pre[b.id]; }));
  if (route === "words/undo" || route === "episode/undo") return undone();
  if (route === "line/flag") { window.__app({ at: Date.now(), flags: b.on ? [...APP.flags, b.line_id] : APP.flags.filter((l) => l !== b.line_id) }); return { ok: true }; }
  if (route === "settings/set") { APP.set[b.key] = b.value; window.__app({ at: Date.now() }); return { ok: true }; }
  if (route === "card/make" || route === "swap/queue") { window.__app({ swaps: b.undo ? APP.swaps.filter((s) => s.word !== b.word) : [{ word: b.word, line: b.line_id, state: "pending", why: "" }] }); return { ok: true, asked: true, id: 7 }; }
  return { ok: true }; };"""
VK = {"q": 81, "ArrowDown": 40, "ArrowRight": 39, "Enter": 13, "Tab": 9}
EP = 2


def _newer(parts, stamp):
    """The next Generate's page of the same library: every word has another number and every sentence another place."""
    parts = copy.deepcopy(parts)
    parts["head"]["stamp"] = str(stamp)
    for c in parts["chunks"]:
        by_ep = {}
        for w in c["w"]:
            by_ep.setdefault(w[5], []).append(w)
        c["w"] = [w for ws in by_ep.values() for w in reversed(ws)]
        for w in c["w"]:
            w[9] = list(reversed(w[9]))
    return parts


class Tab:
    """The journey open in a tab, and the file it came from."""

    def __init__(self, e, path, lang, **build):
        self.e, self.path, self.lang = e, path, lang
        self.url = "file:///" + path.replace("\\", "/")
        self.parts = fx.build(lang, 40, words_per_ep=8, stamp=str(T1), **build)

    def put(self, parts):
        """A Generate puts this page in place."""
        with open(self.path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
            f.write(fx.assemble(parts, extra_js=DOOR))
        os.replace(self.path + ".tmp", self.path)

    def start(self, wi=1, fragment=""):
        self.put(self.parts)
        for url in (self.url, self.url + fragment):        # (opened once to clear what the page kept, then afresh)
            self.e.call("Page.navigate", url="about:blank")
            assert self.e.open(url, seconds=30), self.e.errors()
            if url == self.url:
                self.js("localStorage.clear(), sessionStorage.clear(), true")
        assert self.e.open_wait("window.__J.D.heard")
        self.js(f"(async () => {{ const J = window.__J; await J.loadEp({EP}); J.go({EP}, {wi}); window.__same = 1; }})()")
        self.rest()

    def js(self, expr):
        return self.e.evaluate(expr)

    def app(self, **held):
        self.js(f"window.__app({json.dumps(held)}), true")

    def rest(self, ms=120):
        self.js(f"new Promise((r) => setTimeout(r, {ms}))")

    def back(self):
        """The learner comes back to the tab."""
        heard = self.js("window.__J.D.heard")
        self.js("window.dispatchEvent(new Event('focus')), true")
        assert self.e.open_wait(f"window.__J.D.heard > {heard}")

    def drawn(self, stamp=T2):
        """A Generate ends while the learner is away, and they come back."""
        self.put(_newer(self.parts, stamp))
        self.app(stamp=stamp)
        self.back()

    def key(self, key):
        p = dict(key=key, windowsVirtualKeyCode=VK[key], nativeVirtualKeyCode=VK[key], code=key if len(key) > 1 else "Key" + key.upper())
        text = {"Enter": "\r"}.get(key, key if len(key) == 1 else None)
        self.e.call("Input.dispatchKeyEvent", type="keyDown", **p, **({"text": text} if text else {}))
        self.e.call("Input.dispatchKeyEvent", type="keyUp", **p)
        self.rest()

    def click(self, sel):
        x, y = self.js(f"(() => {{ const r = document.querySelector({json.dumps(sel)}).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()")
        for t in ("mousePressed", "mouseReleased"):
            self.e.call("Input.dispatchMouseEvent", type=t, x=x, y=y, button="left", clickCount=1)

    def show(self, stamp=T2):
        """A press on the line, and the new page heard from."""
        self.click("#newer button")
        assert self.e.open_wait(f"window.__J && !window.__same && window.__J.D.heard && document.getElementById('j-head').textContent.includes('\"stamp\":\"{stamp}\"')"), self.e.errors()
        self.rest()

    @property
    def line(self):
        return self.js("(() => { const el = document.getElementById('newer'); return el.classList.contains('hide') ? null : el.innerText.trim(); })()")

    @property
    def place(self):
        return self.js("[window.__J.S.ep, window.__J.wordNow(window.__J.curWordId())[0], window.__J.S.list, window.__J.S.order]")

    def toast(self):
        return self.js("(() => { const t = document.getElementById('toast'); return t.classList.contains('hide') ? null : [t.firstChild.textContent, !!t.querySelector('button')]; })()")

    def calls(self, *routes):
        return [b for r, b in self.js("window.__calls") if r in routes]


@pytest.fixture(scope="module")
def edge():
    with Edge(1280, 900) as e:
        # Edge gives a page a focus of its own at any moment after its first open, and a focus is a coming back: the line
        # then came where the test had sent none (1 run in 20). Held focused, only the test's own come
        e.call("Emulation.setFocusEmulationEnabled", enabled=True)
        yield e


@pytest.fixture(params=["ja", "zh"])
def tab(request, tmp_path, edge):
    t = Tab(edge, str(tmp_path / f"newer-{request.param}.html"), request.param)
    yield t
    assert not edge.errors(), edge.errors()


@needs_edge
def test_the_line_comes_with_the_next_look_and_one_press_brings_the_new_page_in_at_the_same_word(tab):
    tab.start(wi=3, fragment="#file=" + quote(tab.parts["head"]["eps"][4][1]))      # (*Journey ↗* on another episode)
    assert tab.line is None
    tab.back()
    assert tab.line is None, "nothing newer"
    tab.put(_newer(tab.parts, T2))
    tab.app(stamp=T2)
    tab.rest(400)
    assert tab.line is None and tab.js("window.__same") == 1, "nothing by itself: the page asks no more often than it did"
    spots = """JSON.stringify(["#q", "#door", "#b-list", "#rail", "#stage", "#stage .w, #stage h1, #stage .jp", "#desk"].map((s) => {
        const el = document.querySelector(s); if (!el) return s; const r = el.getBoundingClientRect(); return [s, r.x, r.y, r.width, r.height]; }))"""
    was, place, asked = tab.js(spots), tab.place, len(tab.calls("hello", "state"))
    tab.back()
    assert tab.line == "Your journey is newer · show it"
    assert len(tab.calls("hello", "state")) == asked + 2, "the look it always took: one hello, one state"
    assert tab.js(spots) == was, "nothing moves under the hand"
    tab.key("ArrowDown"), tab.key("ArrowDown")
    place = tab.place
    assert tab.js("window.__same") == 1 and tab.line, "read on: it stays a line"
    tab.show()
    assert tab.place == place and tab.line is None
    tab.back()
    assert tab.line is None and tab.toast() is None, "up to date"


@needs_edge
def test_the_line_answers_enter_when_reached_by_key_and_list_view_stays(tab):
    tab.start()
    tab.js("window.__J.toggleList(), true")
    tab.key("ArrowDown")
    tab.drawn()
    place = tab.place
    assert place[2] is True
    tab.js("document.querySelector('#newer button').focus(), true")
    tab.key("Tab")                                          # (the hand is on the keys)
    tab.js("document.querySelector('#newer button').focus(), true")
    tab.key("Enter")
    assert tab.e.open_wait("window.__J && !window.__same && window.__J.D.heard"), "Enter on the line"
    assert tab.place == place and tab.calls("card/make", "swap/queue") == []


@needs_edge
@pytest.mark.parametrize("narrow", [False, True])
def test_the_line_stands_clear_of_the_page_at_every_width(tab, narrow):
    try:
        for width in (390, 700, 800) if narrow else (1280, 1000):
            tab.e.call("Emulation.setDeviceMetricsOverride", width=width, height=800, deviceScaleFactor=1, mobile=False)
            tab.start()
            tab.drawn()
            seen = tab.js("""(() => { const r = document.querySelector("#newer button").getBoundingClientRect(), hits = [];
                for (const el of document.querySelectorAll(".hd1 *, #stage *, #desk *")) { if (!el.childElementCount && !el.closest("svg") || el.matches("button, input")) {
                  const q = el.getBoundingClientRect();
                  if (q.width && q.height && q.left < r.right && q.right > r.left && q.top < r.bottom && q.bottom > r.top) hits.push(el.outerHTML.slice(0, 90)); } }
                return [r.left >= 0 && r.right <= innerWidth, r.height, hits]; })()""")
            assert seen[0] and seen[1] >= 24, (width, seen)
            assert seen[2] == [], (width, "it covers a part of the page")
    finally:
        tab.e.call("Emulation.setDeviceMetricsOverride", width=1280, height=900, deviceScaleFactor=1, mobile=False)


@needs_edge
def test_an_undo_on_offer_is_still_on_offer_and_undoes(tab):
    tab.start(wi=2)
    word = tab.place[1]
    tab.drawn()
    tab.key("q")                                             # ✓
    assert tab.js("window.__app().marks") == {word: "known"}
    said = tab.toast()
    assert said and said[1] and word in said[0]
    tab.show()
    assert tab.toast() == said and tab.js(f"window.__J.MARK.get({json.dumps(word)})") == "known"
    tab.click("#toast button")
    tab.rest(250)
    assert tab.js("window.__app().marks") == {} and tab.js(f"window.__J.MARK.has({json.dumps(word)})") is False
    assert tab.js("window.__J.LEFT_NOTHING = sessionStorage.getItem('surasura-newer')") is None


@needs_edge
def test_the_undo_of_the_episodes_last_word_takes_back_both_halves_after_the_press(tab):
    tab.start(wi=7)                                          # its last word: ✓ ends the episode too
    word, item = tab.place[1], tab.js(f"window.__J.page.ep({EP}).id")
    tab.js(f"window.__J.PRE.delete({EP}), window.__app({{ pre: {{}} }}), true")
    tab.drawn()
    tab.key("q")
    held = tab.js("window.__app()")
    if not held["pre"]:
        pytest.skip("this fixture's episode can't be pre-studied")
    assert list(held["pre"]) == [str(item)] and held["marks"] == {word: "known"}
    tab.show()
    tab.click("#toast button")
    tab.rest(300)
    assert len(tab.calls("words/undo")) == 1 and len(tab.calls("episode/undo")) == 1
    assert tab.js(f"window.__J.PRE.get({EP}).on") is False and tab.js("window.__app().marks") == {}


@needs_edge
def test_a_card_asked_for_can_still_be_taken_back_and_a_flag_taken_off(tab):
    tab.start(wi=0)
    word = tab.place[1]
    tab.drawn()
    tab.key("Enter")
    asked = tab.js("window.__app().swaps")
    assert [s["word"] for s in asked] == [word] and tab.toast()[1]
    tab.show()
    assert word in tab.toast()[0]
    tab.click("#toast button")
    tab.rest(300)
    took = [b for b in tab.calls("card/make", "swap/queue") if b.get("undo")]
    assert [b["line_id"] for b in took] == [asked[0]["line"]] and tab.js("window.__app().swaps") == []
    tab.js("(window.__same = 1, window.__J.flagLine(window.__J.curWordId(), 0, ['other'], '', true), true)")
    tab.rest(200)
    flagged = tab.js("window.__app().flags")
    assert len(flagged) == 1
    tab.put(_newer(tab.parts, T3)), tab.app(stamp=T3), tab.back()
    tab.show(T3)
    tab.click("#toast button")
    tab.rest(300)
    assert tab.js("window.__app().flags") == [] and tab.calls("line/flag")[-1]["line_id"] == flagged[0]


@needs_edge
def test_the_picked_sentence_and_the_meaning_size_are_as_they_were(tab):
    tab.start(wi=0)
    for wi in range(8):
        tab.js(f"window.__J.go({EP}, {wi}), true")
        if tab.js("document.querySelectorAll('#stage .lines > .ln').length") >= 2:
            break
    tab.drawn()
    tab.key("ArrowRight")
    lit = tab.js("document.querySelector('#stage .ln.sel .tx').innerText")
    tab.click("#b-mszup") if tab.js("document.querySelector('#b-mszup').offsetWidth") else tab.js("window.__J.meaningSize(1), true")
    tab.rest()
    size = tab.js("window.__J.msize()")
    assert size > 100
    tab.show()
    assert tab.js("document.querySelector('#stage .ln.sel .tx').innerText") == lit, "the same sentence, at its new place"
    assert tab.js("window.__J.msize()") == size


@needs_edge
def test_what_waits_to_be_sent_goes_and_its_undo_still_holds_it_back(tab):
    tab.start(wi=2)
    first = tab.place[1]
    tab.drawn()
    tab.app(shut=True)                                       # Surasura closes: the next press waits
    tab.key("q")
    second = tab.place[1]
    tab.key("q")
    assert tab.js("window.__J.QUEUE().length") == 2
    tab.click("#newer button")                               # (the page is there on disk: it needs no Surasura)
    assert tab.e.open_wait("window.__J && !window.__same && window.__J.TIMES.firstWord")
    assert tab.e.open_wait("window.__J.D.state === 'off'")
    tab.rest()
    assert sorted(tab.js("window.__J.QUEUE().map((q) => q.body.marks[0].word)")) == sorted([first, second])
    tab.click("#toast button")                               # the second's Undo: never sent
    tab.rest()
    assert tab.js("window.__J.QUEUE().map((q) => q.body.marks[0].word)") == [first]
    tab.app(shut=False)
    tab.back()
    tab.rest()
    assert tab.js("window.__app().marks") == {first: "known"}


@needs_edge
def test_a_word_marked_and_a_size_set_while_the_generate_ran_are_not_drawn_as_before(tab):
    # the Generate read the lists before the press and stamped its page after it: the new page alone would show neither
    tab.start(wi=2)
    word = tab.place[1]
    tab.key("q")
    tab.js("window.__J.meaningSize(1), true")
    tab.rest()
    size, late = tab.js("window.__J.msize()"), int(time.time() * 1000) + 60_000
    tab.rest(6200)                                           # (its Undo is over)
    tab.drawn(late)
    tab.show(late)
    assert tab.toast() is None
    assert tab.js(f"window.__J.MARK.get({json.dumps(word)})") == "known" and tab.js("window.__J.msize()") == size


@needs_edge
def test_no_line_for_another_librarys_journey_a_study_page_or_one_gone_by_the_press(tab):
    tab.parts["head"]["store"] = "lib-a"
    tab.start()
    tab.app(lib="lib-b")                                     # the library switched: its Generate isn't this page's
    tab.drawn()
    assert tab.line is None
    tab.app(lib="lib-a")
    tab.back()
    assert tab.line, "back in its own library, whose journey is newer"
    tab.app(stamp=None)                                      # the other language's Generate since: no journey of this one
    tab.back()
    assert tab.line is None, "and the line goes with the next look"
    tab.app(stamp=T2), tab.back()
    tab.app(stamp=None)                                      # … or between the look and the press, an Undo on offer
    tab.key("q")
    offered, place = tab.toast(), tab.place
    tab.click("#newer button")
    tab.rest(300)
    assert tab.js("window.__same") == 1 and tab.line is None and tab.toast() == offered and offered[1]
    tab.click("#toast button")
    tab.rest(300)
    assert tab.js("window.__app().marks") == {}
    tab.app(stamp=T2), tab.back()
    assert tab.line
    place = tab.place
    tab.app(stamp=None)
    tab.click("#newer button")
    tab.rest(300)
    assert tab.js("window.__same") == 1 and tab.line is None and tab.place == place
    assert tab.toast() == ["No newer journey here any more: open it from Surasura.", False]
    tab.parts["head"]["scope"] = {"kind": "study", "title": "一", "in_library": True}
    tab.start()
    tab.app(lib="lib-a", stamp=T2), tab.back()
    assert tab.line is None, "one title's own page is no journey"


# --- a Generate of the app's own, through the app's own door ------------------------------------------------------- #

@needs_edge
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_generate_in_its_own_process_is_seen_by_the_open_page_and_the_other_languages_is_not(language, monkeypatch):
    _drawn(language, monkeypatch)
    root = os.environ["SURASURA_TEST_ROOT"]
    with Edge(learners=True) as e:
        j = Journey(e, language)
        j.surasura(True)
        j.open()
        stamp, line = _head(_page(root))["stamp"], "!document.getElementById('newer').classList.contains('hide')"
        j.js("window.__same = 1, window.__J.hello().then(() => true)")
        assert j.js(line) is False
        word = j.press(1, "known")
        assert _until(lambda: word_marks.marks(language).get(word) == "known")
        _generate(root, language)
        assert int(_head(_page(root))["stamp"]) > int(stamp) and j.js("window.__same") == 1
        j.js("window.__J.hello().then(() => true)")
        assert j.js(line) is True
        j.js("document.querySelector('#newer button').click(), true")
        assert e.open_wait("window.__J && !window.__same && window.__J.D.heard", seconds=20), e.errors()
        assert j.js("window.__J.D.state") == "on" and j.js(line) is False, "still joined to Surasura, and up to date"
        assert _until(lambda: j.js("window.__J.QUEUE().length") == 0)
        page = os.path.join(root, "results", gen.REPORT_NAME)
        html = _page(root)
        with open(page, "w", encoding="utf-8", newline="\n") as f:       # the other language's Generate, later still
            f.write(re.sub(r'"lang":"\w+","stamp":"\d+"', '"lang":"%s","stamp":"%d"' % (OTHER[language], time.time() * 1000 + 9e6), html, count=1))
        j.js("window.__J.hello().then(() => true)")
        assert j.js(line) is False
        assert not e.errors(), e.errors()


@pytest.mark.parametrize("language", LANGUAGES)
def test_hello_names_the_librarys_own_page(language, monkeypatch):
    _drawn(language, monkeypatch)
    root = os.environ["SURASURA_TEST_ROOT"]
    monkeypatch.setattr(jr, "_STAMP", None)
    head = _head(_page(root))
    answer = journey_door.hello({"lang": language}, journey_door.App())
    assert answer["library"] == head["store"] == ls.library_name(language, path_utils.get_data_path(language))
    assert answer["render_stamp"] == int(head["stamp"])
    assert journey_door.hello({"lang": OTHER[language]}, journey_door.App())["render_stamp"] is None
    monkeypatch.setattr(journey_door, "library_id", lambda lang: "another-library")
    assert journey_door.hello({"lang": language}, journey_door.App())["render_stamp"] is None
