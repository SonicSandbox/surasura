"""The journey page's Enter: a button the learner reached with Tab answers its own Enter, and nothing else happens; after
a mouse click Enter is the page's, as the Keys sheet says (⇄ its card from this line).

What a wrong answer costs: a card nobody asked for (Enter on ↓ moved on and sent one `card/make` for the word just left),
or the key taken from everyone who uses the mouse. A click leaves its button focused, and Edge calls that focus
`:focus-visible` as soon as any key goes down, so the page itself has to know which hand moved it. Every press here is a
real one, through DevTools: an event made in the page never clicks the focused button. Real words, ja and zh.
"""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import journey_page_fixture as fx  # noqa: E402
from journey_page_edge import find_edge  # noqa: E402

pytestmark = pytest.mark.skipif(find_edge() is None, reason="Edge isn't installed here")

EP = 2                                                   # an episode of eight words, every line of them the store's
DOOR = """window.__calls = []; window.__J_FAKE_DOOR = async (route, b) => {
  if (route !== "hello" && route !== "state") window.__calls.push([route, JSON.parse(JSON.stringify(b))]);
  if (route === "hello") return { ok: true, v: 1, library: null, routes: ["words/mark", "words/undo", "swap/queue", "card/make", "line/choose"] };
  if (route === "state") return { ok: true, at: Date.now(), swaps: [], chosen: [] };
  if (route === "words/mark") return { ok: true, done: b.marks.length, undo_id: "s." + window.__calls.length, stale: [] };
  return { ok: true, asked: true, id: window.__calls.length }; };
document.addEventListener("click", (e) => { const a = e.target.closest("a"); if (a) { e.preventDefault(); window.__calls.push(["link", a.href]); } }, true);"""
VK = {"Tab": 9, "Enter": 13, " ": 32, "ArrowDown": 40}
TEXT = {"Enter": "\r", " ": " "}


class Page:
    def __init__(self, e, url):
        self.e, self.url = e, url

    def start(self, wi=0, lst=False):
        """A fresh page on `EP`'s word `wi`, Surasura open, no press sent yet, nothing focused."""
        for _ in range(2):                                  # (opened once to clear what the page kept, then afresh)
            assert self.e.open(self.url, seconds=30), self.e.errors()
            self.e.evaluate("localStorage.clear(), sessionStorage.clear(), true")
        self.e.evaluate(f"""(async () => {{ const J = window.__J; await J.hello(); await J.loadEp({EP}); J.go({EP}, {wi});
            if (J.S.list !== {json.dumps(lst)}) J.toggleList(); await new Promise((r) => setTimeout(r, 150)); window.__calls.length = 0; }})()""")

    def key(self, key):
        p = dict(key=key, code="Space" if key == " " else key, windowsVirtualKeyCode=VK[key], nativeVirtualKeyCode=VK[key])
        self.e.call("Input.dispatchKeyEvent", type="keyDown", **p, **({"text": TEXT[key]} if key in TEXT else {}))
        self.e.call("Input.dispatchKeyEvent", type="keyUp", **p)
        self.rest()

    def rest(self):
        self.e.evaluate("new Promise((r) => setTimeout(r, 90))")

    def click(self, sel):
        x, y = self.e.evaluate(f"(() => {{ const el = document.querySelector({json.dumps(sel)}); el.scrollIntoView({{ block: 'nearest' }}); "
                               "const r = el.getBoundingClientRect(); return [r.left + Math.min(r.width / 2, 40), r.top + r.height / 2]; })()")
        for t in ("mousePressed", "mouseReleased"):
            self.e.call("Input.dispatchMouseEvent", type=t, x=x, y=y, button="left", clickCount=1)
        self.rest()

    def tab_to(self, sel):
        for _ in range(90):
            self.key("Tab")
            if self.e.evaluate(f"document.activeElement.matches({json.dumps(sel)})"):
                return
        raise AssertionError(f"Tab never reached {sel}")

    @property
    def wi(self):
        return self.e.evaluate("window.__J.S.wi")

    @property
    def word(self):
        return self.e.evaluate("window.__J.wordNow(window.__J.curWordId())[0]")

    def calls(self, *routes):
        got = self.e.evaluate("window.__calls")
        return [b for r, b in got if r in routes]

    def asks(self):
        """The words a card was asked for."""
        return [b["word"] for b in self.calls("card/make", "swap/queue")]


@pytest.fixture(scope="module")
def edge():
    from journey_page_edge import Edge
    with Edge(1280, 900) as e:
        yield e


@pytest.fixture(params=["ja", "zh"])
def page(request, tmp_path, edge):
    path = os.path.join(str(tmp_path), f"enter-{request.param}.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(request.param, 40, words_per_ep=8), extra_js=DOOR))
    p = Page(edge, "file:///" + path.replace("\\", "/"))
    p.lang = request.param
    yield p
    assert not edge.errors(), edge.errors()


def test_enter_on_a_button_reached_with_tab_does_that_buttons_one_thing(page):
    page.start()
    page.tab_to('#stage [data-act="next"]')
    page.key("Enter")
    assert page.wi == 1 and page.calls("card/make", "swap/queue", "line/choose") == []      # on, and no card asked
    page.start()
    page.tab_to('#stage [data-act="known"]')
    page.key("Enter")
    assert len(page.calls("words/mark")) == 1 and page.asks() == []
    page.start()
    page.tab_to("#b-meaning")
    was = page.e.evaluate("!!window.__J.S.open.meaning")
    page.key("Enter")
    assert page.e.evaluate("!!window.__J.S.open.meaning") is not was and page.asks() == []
    page.key("Enter")                                      # its Hide: the same key again
    assert page.e.evaluate("!!window.__J.S.open.meaning") is was and page.asks() == []


def test_enter_on_a_link_opens_it_and_asks_no_card_and_on_the_pick_button_asks_once(page):
    page.start()
    if page.lang == "ja":                                  # (the word's look-up link is Japanese only)
        page.tab_to("a[href]")
        page.key("Enter")
        assert len(page.calls("link")) == 1 and page.asks() == []
        page.start()
    word = page.word
    page.tab_to('#stage [data-act="pick"]')
    page.key("Enter")
    assert page.asks() == [word] and page.wi == 0


def test_enter_on_the_page_asks_for_this_lines_card(page):
    page.start()
    word = page.word
    page.key("Enter")
    assert page.asks() == [word] and page.wi == 0


def test_after_a_mouse_click_enter_is_the_pages_and_the_clicked_button_is_not_pressed_again(page):
    page.start()
    page.click('#stage [data-act="next"]')
    assert page.wi == 1 and page.asks() == []
    word = page.word
    page.key("Enter")
    assert page.asks() == [word] and page.wi == 1          # ⇄ from this line: not one word further
    page.start()
    page.click('#stage [data-act="next"]')
    page.key("ArrowDown")                                  # (a key between: Edge now calls the button :focus-visible)
    word = page.word
    page.key("Enter")
    assert page.asks() == [word] and page.wi == 2
    page.start()
    page.click("#b-meaning")
    shown = page.e.evaluate("!!window.__J.S.open.meaning")
    page.key("Enter")
    assert page.asks() == [page.word] and page.e.evaluate("!!window.__J.S.open.meaning") is shown
    page.start()
    page.click('#stage [data-act="known"]')
    word = page.word
    page.key("Enter")
    assert page.asks() == [word] and len(page.calls("words/mark")) == 1


def test_after_a_click_on_a_line_enter_asks_for_that_line(page):
    for wi in range(8):                                    # (the first word with a second line)
        page.start(wi)
        if page.e.evaluate("""!!document.querySelector('#stage .ln[data-li="1"]')"""):
            break
    word = page.word
    page.click('#stage .ln[data-li="1"] .tx')
    chosen = page.calls("line/choose")
    assert [b["word"] for b in chosen] == [word] and page.asks() == []
    page.key("Enter")
    asked = page.calls("card/make", "swap/queue")
    assert [(b["word"], b["line_id"]) for b in asked] == [(word, chosen[0]["line_id"])] and page.wi == wi


def test_tab_after_a_click_gives_the_button_its_enter_back_and_a_click_after_tab_the_page(page):
    page.start()
    page.click('#stage [data-act="next"]')
    page.tab_to('#stage [data-act="prev"], #stage [data-act="next"], #stage [data-act="known"]')
    page.key("Enter")
    assert page.asks() == []
    page.start()
    page.tab_to('#stage [data-act="next"]')
    page.click('#stage [data-act="next"]')                 # the very button Tab had reached: its focus never moved
    word = page.word
    page.key("Enter")
    assert page.asks() == [word] and page.wi == 1


def test_in_list_view_enter_after_a_click_on_a_card_asks_for_that_card(page):
    page.start(lst=True)
    page.click('#stage .lc[data-k="1"] .wrow')
    word = page.word
    assert page.wi == 1
    page.key("Enter")
    assert page.asks() == [word]


def test_space_stays_the_next_word_wherever_the_focus_is_one_press_one_thing(page):
    # The Keys sheet: ↓ / Space next word. It never did two things at once, so it stays the page's.
    page.start()
    page.tab_to('#stage [data-act="known"]')
    page.key(" ")
    assert page.wi == 1 and page.e.evaluate("window.__calls") == []
