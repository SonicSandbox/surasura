"""The journey page's presses that did more than they were asked: each does its own work only, and shows what it did before.

What a wrong answer costs: the light on one word while the keys act on another, a place that slips after the press, or an
end card only passed by counted as read. The real page in headless Edge on the fixture's real words, ja and zh.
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

EP, WORDS = 3, 100                                       # an episode of a hundred words
DOOR = """window.__calls = []; window.__said = { swaps: [], chosen: [] }; window.__J_FAKE_DOOR = async (route, b) => {
  window.__calls.push([route, JSON.parse(JSON.stringify(b))]);
  if (route === "hello") return { ok: true, v: 1, library: null, routes: ["words/mark", "words/undo", "swap/queue", "card/make", "line/choose", "episode/prestudied", "find/words", "find/lines"] };
  if (route === "state") return Object.assign({ ok: true, at: Date.now() }, JSON.parse(JSON.stringify(window.__said)));
  if (route === "find/words") return { ok: true, words: [], total: 0 };
  if (route === "find/lines") return { ok: true, lines: [], key: ["", ""], known: false };
  if (route === "words/mark") return { ok: true, done: b.marks.length, undo_id: "s." + window.__calls.length, stale: [] };
  return { ok: true, asked: true, on: true, id: window.__calls.length }; };
window.nap = (ms) => new Promise((r) => setTimeout(r, ms));
window.rested = async () => { for (let n = 0, was = ""; n < 3;) { await nap(60); const st = document.getElementById("stage"), now = st.scrollTop + " " + st.scrollHeight + " " + st.querySelectorAll(".lc.far").length; n = now === was ? n + 1 : 0; was = now; } };
window.at = () => { const st = document.getElementById("stage"), c = st.querySelectorAll(".lc.cur"), J = window.__J;
  return { lit: c.length === 1 ? Number(c[0].dataset.k) : -c.length - 1, wi: J.S.wi, rail: Number(document.querySelector("#rail .rw.cur").dataset.k), word: J.wordNow(J.curWordId())[0],
    shown: c.length ? c[0].querySelector(".wrow .w").textContent : "", top: c.length ? Math.round(c[0].getBoundingClientRect().top - st.getBoundingClientRect().top) : null, end: st.scrollHeight - st.clientHeight - st.scrollTop < 2 }; };
{ const T = window.setTimeout, X = window.clearTimeout; let n = 1e9; window.__looks = [];      // the page's look at its asks: held, and run when a test says so
  window.setTimeout = (f, ms, ...a) => String(f).includes("readSwaps") && ms >= 10000 ? (window.__looks.push({ id: ++n, f, ms }), n) : T(f, ms, ...a);
  window.clearTimeout = (id) => { window.__looks = window.__looks.filter((x) => x.id !== id); X(id); };
  window.look = async () => { const x = window.__looks.shift(); await x.f(); await nap(30); }; window.looks = () => window.__looks.map((x) => x.ms); }
window.side = (k) => document.querySelector(`#rail .rw[data-k="${k}"]`).click();"""


@pytest.fixture(scope="module")
def edge():
    from journey_page_edge import Edge
    with Edge(1280, 900) as e:
        yield e


@pytest.fixture(params=["ja", "zh"])
def page(request, tmp_path, edge):
    """-> run(js): a fresh page on the long episode, Surasura open; `js`'s own answer."""
    path = os.path.join(str(tmp_path), f"quick-{request.param}.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(request.param, 6, words_per_ep=WORDS), extra_js=DOOR))
    url = "file:///" + path.replace("\\", "/")

    def run(js, lst=True):
        for _ in range(2):                                  # (opened once to clear what the page kept, then afresh)
            assert edge.open(url, seconds=30), edge.errors()
            edge.evaluate("localStorage.clear(), sessionStorage.clear(), true")
        return edge.evaluate(f"""(async () => {{ const J = window.__J, st = document.getElementById("stage"), $$ = (q) => [...document.querySelectorAll(q)];
            await J.hello(); await J.loadEp({EP}); J.go({EP}, 0); if (J.S.list !== {json.dumps(lst)}) J.toggleList(); await rested(); window.__calls.length = 0; {js} }})()""")
    run.lang = request.param
    yield run
    assert not edge.errors(), edge.errors()


# ---- List: a word pressed in the side list ------------------------------------------------------------------------------

def test_a_word_pressed_in_the_side_list_moves_the_light_and_keeps_every_card(page):
    got = page("""const cards = $$("#stage .lc"), out = [];
      for (const k of [80, 1, 99, 55, 55, 4, 98, 32]) { side(k); const now = at(); await rested(); out.push([k, now, at(), $$("#stage .lc").every((c, n) => c === cards[n])]); }
      return out;""")
    for k, now, rested, same in got:
        assert same, f"{k}: the cards were drawn anew"
        for x in (now, rested):
            assert (x["lit"], x["wi"], x["rail"]) == (k, k, k) and x["shown"], (k, x)
            assert abs(x["top"]) <= 1 or x["end"] and x["top"] > 0, (k, x)                   # its card at the top, then too


def test_the_keys_act_on_the_word_just_pressed(page):
    got = page("""side(80); await rested(); const word = at().word; J.doAction("known"); await nap(80);
      return { word, marked: __calls.filter(([r]) => r === "words/mark").map(([, b]) => b.marks[0].word), seen: __calls.filter(([r]) => r === "episode/prestudied").length };""")
    assert got["marked"] == [got["word"]] and got["seen"] == 0


def test_a_press_near_the_end_never_counts_the_episode_as_read(page):
    """Its end card comes on screen with the last word: brought there by the press, not read to."""
    got = page(f"""side({WORDS - 1}); await nap(1700); return __calls.filter(([r]) => r === "episode/prestudied").length;""")
    assert got == 0


def test_the_end_card_reached_right_after_a_press_stays_where_the_keys_are(page):
    """While the cards above still get their real heights the list grows shorter under him: no scroll of his."""
    got = page("""side(99); await nap(40); document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true })); const out = [];
      for (let n = 0; n < 12; n++) { out.push(J.S.wi); await nap(60); } await rested(); return [...out, J.S.wi, $$("#stage .lc.cur").length];""")
    assert got == [100] * 13 + [0]


def test_what_changed_since_the_list_was_drawn_shows_at_the_press(page):
    """Another order, a mark, and the end card's count: a card kept from before would show the old one."""
    got = page("""const id = J.seq(J.S.ep)[40]; J.setOrder("freq"); await rested(); const k = J.seq(J.S.ep).indexOf(id); side(k); await rested(); const other = at();
      J.markWord("known", id); await nap(80); side(k ? 0 : 1); await rested();
      return { other, k, word: J.wordNow(id)[1] || J.wordNow(id)[0], left: document.querySelector("#stage .lend [data-left]").textContent, want: J.page.left(J.S.ep), on: $$(`#stage .lc[data-k="${k}"] .btn.lit`).length };""")
    assert got["other"]["lit"] == got["k"] and got["other"]["shown"] == got["word"]
    assert got["on"] == 1 and f"{got['want']} still to learn" in got["left"]


@pytest.mark.parametrize("change", [
    "J.prestudied(EP);", "J.prestudied(EP + 1);", "J.markWord('known', J.seq(EP + 1)[0]);",
    "J.D.routes = J.D.routes.filter((r) => r !== 'card/make' && r !== 'swap/queue');"],       # (the door said it has none of it)
    ids=["this-episode-pre-studied", "the-next-pre-studied", "a-word-of-the-next-known", "no-more-cards-asked"])
def test_after_a_press_every_card_is_as_a_list_drawn_anew_shows_it(page, change):
    """Whatever came between the drawing and the press: a card, or the end card, kept from before would show the old state."""
    got = page("const EP = J.S.ep; await J.loadEp(EP + 1); side(30); await rested();" + change + """ await nap(300); side(60); await rested();
      const all = () => $$("#stage .lc, #stage .lend").map((c) => c.innerHTML), kept = all(); J.drawWord(); await rested(); const anew = all();
      return [kept.length, anew.length, kept.flatMap((h, k) => h === anew[k] ? [] : [k])];""")
    assert got == [WORDS + 1, WORDS + 1, []]


def test_scrolling_back_up_after_a_press_meets_real_heights(page):
    """A card above with a guessed height would turn real under him and move the page."""
    got = page("""side(90); await rested(); const left = $$("#stage .lc.far").filter((c) => Number(c.dataset.k) < 90).length, h = st.scrollHeight;
      for (let n = 0; n < 12; n++) { st.scrollTop -= 300; await nap(30); } await rested(); return { left, h, now: st.scrollHeight, at: at() };""")
    assert got["left"] == 0 and abs(got["now"] - got["h"]) <= 1 and got["at"]["lit"] == got["at"]["wi"], got


# ---- a second card asked while the first one waits ----------------------------------------------------------------------

ASKS = """const said = (w, l) => window.__said.swaps.push({ word: w, line: l, state: "pending", why: "Connect makes it at its next turn." });
      const free = J.seq(J.S.ep).filter((id) => { const w = J.wordNow(id); return !J.hasCard(w) && w[9].length > 1 && [0, 1].every((k) => J.srcOf(id, w[9][k][1])[5] != null); });
      const ask = async (id) => { J.go(J.S.ep, J.seq(J.S.ep).indexOf(id)); await nap(40); const w = J.wordNow(id); said(w[0], J.lineId(w[9][0], J.srcOf(id, w[9][0][1]))); await J.pickLine(0); await nap(60); };
      """


def test_a_second_card_asked_is_looked_for_as_soon_as_the_first_was(page):
    got = page(ASKS + """await ask(free[0]); const waits = [looks()];
      for (let n = 0; n < 4; n++) { await look(); waits.push(looks()); }
      await ask(free[1]); const second = looks(); const reads = __calls.filter(([r, b]) => r === "state" && b.only).length;
      await look(); return { waits, second, after: looks(), reads, more: __calls.filter(([r, b]) => r === "state" && b.only).length - reads };""", lst=False)
    assert got["waits"] == [[10000], [20000], [40000], [60000], [60000]]                     # one look at a time, rarer while nothing changes
    assert got["second"] == [10000], got                                                     # one still, and soon
    assert got["after"] == [20000] and got["more"] == 1, got


def test_a_sentence_only_chosen_never_brings_the_look_forward(page):
    """No card is asked by it, so there is nothing new to look for."""
    got = page(ASKS + """await ask(free[0]); for (let n = 0; n < 3; n++) await look(); J.go(J.S.ep, J.seq(J.S.ep).indexOf(free[1])); await nap(40);
      J.chooseLine(1); await nap(80); return [looks(), __calls.filter(([r]) => r === "line/choose").length];""", lst=False)
    assert got == [[60000], 1]


def test_a_card_asked_while_the_page_is_out_of_sight_sets_no_second_look(page):
    got = page(ASKS + """await ask(free[0]); for (let n = 0; n < 3; n++) await look(); Object.defineProperty(document, "visibilityState", { get: () => "hidden", configurable: true });
      await ask(free[1]); const hidden = looks(); await look(); const after = looks(); delete document.visibilityState; await J.readSwaps(); return [hidden, after, looks().length];""", lst=False)
    assert got[0] == [60000] and got[1] == [] and got[2] == 1, got


# ---- F: the pitch of this word ------------------------------------------------------------------------------------------

READS = """const reads = () => $$('#stage [data-r="reading"]').map((el) => el.innerHTML), moved = (a, b) => a.flatMap((h, k) => h === b[k] ? [] : [k]);
      const down = () => document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true, cancelable: true }));
      """


@pytest.mark.parametrize("setting", ["hidden", "shown"])
def test_f_shows_or_hides_the_pitch_of_this_word_alone(page, setting):
    got = page(READS + f"""J.SET.pitch = "{setting}"; J.drawPart("reading"); side(7); await rested(); const was = reads(), out = [];
      J.doAction("pitch"); out.push(moved(was, reads())); J.doAction("pitch"); out.push(moved(was, reads()));
      J.doAction("pitch"); down(); await rested(); out.push([J.S.wi, moved(was, reads())]);
      side(7); await rested(); J.doAction("pitch"); side(20); await rested(); out.push(moved(was, reads()));
      J.doAction("pitch"); side(20); await rested(); out.push(moved(was, reads())); return [out, J.SET.pitch];""")
    assert got == [[[7], [], [8, []], [], []], setting]      # the word he left is as before, and the setting never changes


@pytest.mark.parametrize("setting", ["hidden", "shown"])
def test_f_in_the_word_view_turns_it_until_the_word_is_left_or_the_setting_changes(page, setting):
    got = page(READS + f"""J.SET.pitch = "{setting}"; J.go(J.S.ep, 7); await nap(60); const was = reads()[0], out = [];
      const same = () => reads()[0] === was; J.doAction("pitch"); out.push(same()); J.step(1); J.step(-1); out.push(same());
      J.doAction("pitch"); J.setSetting("pitch", "{setting}"); out.push(same()); return out;""", lst=False)
    assert got == [False, True, True]


# ---- the search: the page's own matches first, Surasura asked as rarely as before ----------------------------------------

TYPE = """await J.buildSearch(); const q = document.getElementById("q"), words = [5, 9, 14].map((k) => J.wordNow(J.seq(J.S.ep)[k])[0]); q.focus();
      const type = (v, more) => { q.value = v; q.dispatchEvent(new InputEvent("input", { bubbles: true, ...more })); };
      const raw = () => (J.FOUND().F || {}).raw, asked = () => __calls.filter(([r]) => r === "find/words").map(([, b]) => b.q), until = async (f) => { const t = performance.now(); while (!f() && performance.now() - t < 3000) await nap(1); return performance.now() - t; };
      """


def test_the_pages_own_matches_come_before_surasura_is_asked(page):
    got = page(TYPE + """type(words[0]); await until(() => raw() === words[0]); const then = asked(), shown = J.FOUND().RES.length;
      await until(() => asked().length); await nap(80); return [then, shown > 0, asked().length, asked()[0] === words[0]];""", lst=False)
    assert got == [[], True, 1, True]


def test_typing_on_asks_surasura_once_for_the_newest_text_alone(page):
    """Each key shows the page's matches; the app hears only of the text the typing rested on, never an older one."""
    got = page(TYPE + """const seen = []; for (const w of [words[0], words[1], words[2]]) { type(w); await until(() => raw() === w); seen.push(asked().length); }
      await nap(500); return [seen, asked().length, asked()[0] === words[2], raw() === words[2]];""", lst=False)
    assert got == [[0, 0, 0], 1, True, True]


def test_an_open_composition_asks_surasura_nothing_and_its_end_asks_once(page):
    got = page(TYPE + """type(words[0], { isComposing: true }); await nap(400); const open = [raw() === words[0], asked().length];
      q.dispatchEvent(new CompositionEvent("compositionend", { bubbles: true })); await nap(400); return [open, asked().length];""", lst=False)
    assert got == [[True, 0], 1]


def test_emptied_while_surasura_is_about_to_be_asked_shows_nothing_and_asks_nothing(page):
    got = page(TYPE + """type(words[0]); await until(() => raw() === words[0]); type(""); await nap(400);
      return [asked().length, J.FOUND().F, document.getElementById("res").classList.contains("hide")];""", lst=False)
    assert got == [0, None, True]
