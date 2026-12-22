"""J-PLACE: what a move through the journey may write, and where it leaves the learner — the app's own page in headless
Edge on the fixture's real words (ja + zh), with a stand-in door that keeps its state across a reload.

1. **An episode is pre-studied once it was read to its end**: forward, past its last word, at a reading pace (that word,
   or the end card after it, on screen one full second; ✓ / ⊘ on that word is reading it). Never by landing on an end
   card: ↑ from the next episode's first word, a turned page, a filter that empties or shortens the list, ↓ held or
   tapped through short chapters, an end card the page itself brought on screen, a reload. A mark made this way says so, with Undo.
   What a wrong mark costs: with *Mine only episodes I've pre-studied* on, Connect makes the cards of an episode he
   never read, ahead of the one he did (three chapters of a book, marked within three seconds).
2. **His place is a word, not a number**: a new list, another order, a filter there and back, and the Undo of a ✓ keep
   him on it; the number stands in only once the word is gone.
"""
import copy
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import journey_page_fixture as fx  # noqa: E402
from journey_page_edge import Edge, find_edge  # noqa: E402

pytestmark = pytest.mark.skipif(not find_edge(), reason="Edge isn't installed")

# The door: marks and pre-studied episodes kept in sessionStorage, by the store's rules (an "end" only where the episode
# was never touched; an Undo puts back what was there). `pn` / the render's own marks are left out: every episode starts
# unmarked, but those the fixture draws marked (`pick` leaves them alone).
DOOR = r"""
(() => {
  try { sessionStorage.setItem("surasura-door", JSON.stringify({ port: 9, token: "x" })); } catch (e) {}
  const st = JSON.parse(sessionStorage.getItem("t-door") || '{"marks":{},"pre":{},"undo":[]}');
  const save = () => sessionStorage.setItem("t-door", JSON.stringify(st));
  window.__D = st; window.__CALLS = [];
  window.__J_FAKE_DOOR = async (route, b) => {
    window.__CALLS.push([route, JSON.parse(JSON.stringify(b))]);
    await new Promise((r) => setTimeout(r, 5));
    const h = window.__J.page.head;
    switch (route) {
      case "hello": return { ok: true, version: 1, library: h.library, routes: ["words/mark", "words/undo", "episode/prestudied", "episode/undo", "episode/seen", "line/choose"] };
      case "state": { const pre = {}; for (const k in st.pre) if (st.pre[k].at) pre[k] = st.pre[k]; return { ok: true, at: Date.now(), marks: st.marks, prestudied: pre, swaps: [] }; }
      case "words/mark": { const m = b.marks[0]; st.undo.push(["m", m.word, st.marks[m.word] || ""]); if (m.mark) st.marks[m.word] = m.mark; else delete st.marks[m.word]; save(); return { ok: true, done: 1, undo_id: st.undo.length, stale: [] }; }
      case "episode/prestudied": {
        const was = st.pre[b.id] || null;
        if (b.why === "end" && was) return { ok: true, on: !!was.at, at: was.at, by: was.by, undo_id: null };
        st.undo.push(["p", b.id, was]); st.pre[b.id] = b.on ? { at: "2026-12-21", by: b.why } : { at: null, by: "off" }; save();
        return { ok: true, on: b.on, at: st.pre[b.id].at, by: st.pre[b.id].by, undo_id: st.undo.length };
      }
      case "words/undo": case "episode/undo": {
        const [what, k, was] = st.undo[b.undo_id - 1], at = what === "m" ? st.marks : st.pre;
        if (was) at[k] = was; else delete at[k];
        save(); return { ok: true, done: true };
      }
      case "line/choose": return { ok: true, chosen: true, moved: false, after: false };
      case "episode/seen": return { ok: true, seen: b.keys.length };
      default: return { ok: false, kind: "not_yet" };
    }
  };
  window.__w = (ms) => new Promise((r) => setTimeout(r, ms));
  window.__k = (key, repeat) => document.body.dispatchEvent(new KeyboardEvent("keydown", { key, repeat: !!repeat, bubbles: true, cancelable: true }));
  const $ = (s) => document.querySelector(s);
  window.__at = () => { const J = window.__J, id = J.curWordId(), w = id != null ? J.wordNow(id) : null; return { ep: J.S.ep, wi: J.S.wi, word: w ? w[0] : null, end: !!$("#stage .end") }; };
  window.__on = (i) => window.__J.page.ep(i).pre.on;
  window.__toast = () => $("#toast").classList.contains("hide") ? "" : $("#toast span").textContent;
  window.__quiet = () => $("#toast").classList.add("hide");
  // runs of `n` episodes one after the other in his way (none watched, none marked or un-marked here), each with words
  window.__run = async (n, least, most) => {
    const J = window.__J, out = [];
    for (let i = 0; i < J.page.count(); i++) {
      const e = J.page.ep(i);
      if (e.watched || !e.new) continue;
      if (e.pre.on || e.pre.by || e.new < least || e.new > (most || 99)) { out.length = 0; continue; }
      out.push(i); await J.loadEp(i);
      if (out.length === n) return out;
    }
    throw new Error("no such run in the fixture");
  };
  // the learner reads episode i's last word, then goes on
  window.__read = async (i) => { const J = window.__J; J.go(i, J.seq(i).length - 1); await __w(J.D14_MS + 60); __quiet(); __k("ArrowDown"); };
})();
"""


class Page:
    def __init__(self, edge, lang, folder):
        self.e, self.lang = edge, lang
        self.path = os.path.join(str(folder), f"place-{lang}.html")
        self.parts = fx.build(lang, 40)

    def write(self, parts=None):
        with open(self.path, "w", encoding="utf-8", newline="\n") as f:
            f.write(fx.assemble(parts or self.parts, extra_js=DOOR))

    def open(self):
        assert self.e.open("file:///" + self.path.replace("\\", "/"), seconds=60), self.e.errors()
        assert self.e.open_wait("window.__J.D.heard > 0 && !Object.keys(window.__J.QUEUE()).length"), self.e.errors()

    def js(self, body):
        return self.e.evaluate("(async () => { const J = window.__J, $ = (s) => document.querySelector(s); " + body + " })()")


@pytest.fixture(scope="module", params=["ja", "zh"])
def shared(request, tmp_path_factory):
    with Edge(1300, 900) as e:
        yield Page(e, request.param, tmp_path_factory.mktemp("place"))


@pytest.fixture
def p(shared):
    """The page opened for the first time: nothing kept from the test before."""
    shared.write()
    shared.e.open("file:///" + shared.path.replace("\\", "/"), seconds=60)
    shared.e.evaluate("localStorage.clear(), sessionStorage.clear(), true")
    shared.open()
    yield shared
    assert shared.e.errors() == []


# ---- 1. what marks an episode ------------------------------------------------------------------------------------- #
def test_going_back_or_turning_pages_onto_an_end_card_marks_nothing(p):
    # ↑ from an episode's first word shows the one before's end card: he never read it, nothing is written
    got = p.js("""const [a, b, c] = await __run(3, 2), r = {};
      J.go(c, 0); await __w(30); __k("ArrowUp"); await __w(J.D14_MS + 200); r.up = [__at(), __on(b)];
      J.go(b, -1); await __w(J.D14_MS + 200); r.jump = [__at(), __on(b)];
      __k("PageUp"); __k("PageDown"); __k("PageDown"); __k("PageUp"); await __w(60);
      r.any = [a, b, c].filter(__on); r.sent = __CALLS.filter((x) => x[0] === "episode/prestudied").length; r.b = b; return r;""")
    assert got["up"][0]["ep"] == got["b"] and got["up"][0]["end"], got       # still where ↑ always went
    assert got["up"][1] is False and got["jump"][1] is False and got["any"] == [] and got["sent"] == 0, got


def test_down_held_or_tapped_through_short_chapters_marks_none_of_them(p):
    # the real case: three chapters, 25 words, marked at :17, :19 and :20 — ↓ held (key repeat) or tapped, never read
    got = p.js("""const run = await __run(3, 1), r = { run }, words = run.reduce((n, i) => n + J.seq(i).length, 0);
      const past = async (repeat, gap) => { J.go(run[0], 0); for (let k = 0; k < words + run.length && J.S.ep <= run[2]; k++) { __k("ArrowDown", repeat && k > 0); await __w(gap); } return [J.S.ep > run[2], run.filter(__on)]; };
      r.held = await past(true, 33); r.tapped = await past(false, 60); await __w(J.D14_MS + 200);
      // held, and let go just on an end card: no reading either
      J.go(run[0], 0); for (let k = 0; k < J.seq(run[0]).length; k++) { __k("ArrowDown", true); await __w(33); }
      r.at = __at(); await __w(J.D14_MS + 200);
      // a slow keyboard: its first repeat only after a second on the last word
      J.go(run[0], J.seq(run[0]).length - 1); await __w(J.D14_MS + 60); __k("ArrowDown", true); await __w(60); r.slow = __at().end; r.letGo = run.filter(__on); r.sent = __CALLS.filter((x) => x[0] === "episode/prestudied").length; return r;""")
    assert got["held"] == [True, []] and got["tapped"] == [True, []], got
    assert got["at"]["end"] and got["slow"] and got["letGo"] == [] and got["sent"] == 0, got


def test_a_filter_never_reads_an_episode_for_him(p):
    # the filter key near an episode's end shortens or empties its list under him; pages turned with a filter on land
    # on "none of its words": neither is reading
    got = p.js("""for (let i = 0; i < J.page.count(); i++) await J.loadEp(i);
      const r = { bad: [], emptied: 0, turned: 0 };
      for (let i = 0; i < J.page.count(); i++) { const e = J.page.ep(i); if (e.watched || !e.new || e.pre.on || e.pre.by) continue;
        for (const f of [1, 2, 3]) { J.setFilter(0); J.go(i, e.new - 1); await __w(2); J.setFilter(f); if (!J.seq(i).length) r.emptied++; if (__on(i)) r.bad.push(["key", i, f]); } }
      J.setFilter(3); J.go(0, 0);
      for (let n = 0; n < 40; n++) { const was = J.S.ep; __k("PageDown"); await __w(2); if (J.S.ep === was) break; r.turned++; if (__at().end && __on(J.S.ep)) r.bad.push(["page", J.S.ep]); }
      // ... and staying on one it emptied, then ↓ on from it
      const none = (await (async () => { for (let i = 0; i < J.page.count(); i++) { const e = J.page.ep(i); if (!e.watched && e.new && !e.pre.on && !e.pre.by && !J.seq(i).length) return i; } })());
      J.go(none, 0); await __w(J.D14_MS + 200); __k("ArrowDown"); await __w(30); if (__on(none)) r.bad.push(["stay", none]);
      r.sent = __CALLS.filter((x) => x[0] === "episode/prestudied").length; return r;""")
    assert got["emptied"] and got["turned"] > 3, got
    assert got["bad"] == [] and got["sent"] == 0, got


def test_an_episode_read_to_its_end_is_marked_at_once_says_so_and_undo_sticks(p):
    # what must stay: read to the end = pre-studied, a filter that leaves one word on or not. It says so (with Focus on
    # too, where the rail's stone is faded), its Undo takes it back, and the same end card doesn't mark it again
    got = p.js("""const [a, b] = await __run(2, 3), r = {}; J.toggleFocus(true);
      await __read(a); await __w(40); r.read = [__on(a), J.page.ep(a).pre.by, __toast(), J.page.ep(a).title];
      r.sent = __CALLS.filter((x) => x[0] === "episode/prestudied").map((x) => [x[1].id, x[1].on, x[1].why]); r.id = J.page.ep(a).id;
      $("#toast button").click(); await __w(60); r.undone = [__on(a), JSON.stringify(__D.pre)];
      __k("ArrowUp"); await __w(J.D14_MS + 60); __k("ArrowDown"); await __w(60); r.again = [__at().end, __on(a)];
      J.setFilter(0); let f = 0, one = -1;
      for (f = 1; f < 4 && one < 0; f++) { J.setFilter(f); for (let i = 0; i < J.page.count(); i++) { await J.loadEp(i); const e = J.page.ep(i); if (!e.watched && !e.pre.on && !e.pre.by && J.seq(i).length === 1 && e.new > 1) { one = i; break; } } }
      r.one = one; await __read(one); await __w(40); r.filtered = [__on(one), /Pre-studied/.test(__toast())]; return r;""")
    assert got["read"][:2] == [True, "end"], got
    assert "✧ Pre-studied" in got["read"][2] and got["read"][3] in got["read"][2], got
    assert got["sent"] == [[got["id"], True, "end"]], got
    assert got["undone"] == [False, "{}"], got
    assert got["again"] == [True, False], "he took it back: the same end card leaves it un-marked"
    assert got["one"] >= 0 and got["filtered"] == [True, True], got


def test_an_episode_he_un_marked_stays_so_after_a_reload_and_nothing_says_otherwise(p):
    # un-marked from the menu, the page reopened, read to its end again: the store keeps his press, so no toast claims it
    a = p.js("""const [a] = await __run(1, 2); J.prestudied(a, "press"); await __w(60); J.prestudied(a, "unmark"); await __w(60); J.go(a, 0); await __w(450); return a;""")
    p.open()
    got = p.js("""const a = %d, r = {}; await __read(a); await __w(80); r.end = [__at().end, __on(a), __toast()]; __k("ArrowUp"); __k(J.KEYS().known); await __w(80);
      r.known = [__at().end, __on(a), __toast()]; return r;""" % a)
    assert got["end"] == [True, False, ""], got
    assert got["known"][:2] == [True, False] and "Known" in got["known"][2] and "Pre-studied" not in got["known"][2], got


def test_a_quick_last_word_counts_once_its_end_card_stays_a_second(p):
    got = p.js("""const [a, b] = await __run(2, 2), r = {};
      J.go(a, J.seq(a).length - 1); await __w(100); __k("ArrowDown"); await __w(100); r.soon = __on(a); await __w(J.D14_MS); r.after = [__on(a), /Pre-studied/.test(__toast())];
      // left before its second: the time starts again
      J.go(b, J.seq(b).length - 1); await __w(100); __k("ArrowDown"); await __w(600); __k("ArrowUp"); __k("ArrowDown"); await __w(600); r.left = __on(b);
      J.go(a, 0); await __w(J.D14_MS); r.gone = __on(b); return r;""")
    assert got["soon"] is False and got["after"] == [True, True], got
    assert got["left"] is False and got["gone"] is False, got


@pytest.mark.parametrize("listed", [False, True])
def test_known_on_the_last_word_is_one_press_with_one_undo(p, listed):
    # ✓ on the last word marks the word and ends the episode (List's key too): one toast names both, its Undo takes both
    # back, and he is on that word again
    got = p.js("""const [a] = await __run(1, 2), r = {}; """ + ("J.toggleList(); " if listed else "") + """J.go(a, J.seq(a).length - 1); await __w(100); r.was = __at();
      __k(J.KEYS().known); await __w(80); r.now = [__at().end, __on(a), __toast()]; $("#toast button").click(); await __w(80);
      r.back = __at(); r.on = __on(a); r.mark = J.MARK.has(r.was.word); r.kept = [JSON.stringify(__D.marks), JSON.stringify(__D.pre)]; return r;""")
    assert got["now"][:2] == [True, True], got
    assert "✓ Known" in got["now"][2] and "✧ Pre-studied" in got["now"][2], got
    assert got["back"] == got["was"] and got["on"] is False and got["mark"] is False, got
    assert got["kept"] == ["{}", "{}"], got


def test_a_word_shown_again_starts_its_second_again(p):
    # the last word seen for a moment, then another episode's card, then back and on: he hasn't read it for a second
    got = p.js("""let a = -1, z = -1; for (let i = 0; i < J.page.count(); i++) { const e = J.page.ep(i); if (e.watched) continue; if (!e.new && z < 0) z = i; if (e.new && !e.pre.on && !e.pre.by && a < 0) a = i; }
      const r = { found: [a >= 0, z >= 0] }, last = J.seq(a).length - 1; await J.loadEp(a);
      J.go(a, last); await __w(80); J.go(z, 0); await __w(J.D14_MS + 60); J.go(a, last); await __w(30); __k("ArrowDown"); await __w(60); r.on = __on(a);
      __k("ArrowUp"); J.toggleList(); await __w(J.D14_MS); J.toggleList(); await __w(30); __k("ArrowDown"); await __w(60); r.list = __on(a); return r;""")
    assert got["found"] == [True, True] and got["on"] is False and got["list"] is False, got


@pytest.mark.parametrize("listed", [False, True])
def test_a_click_that_chooses_a_sentence_is_no_step_and_marks_nothing(p, listed):
    # on the last word its second is up, in List the page brought the end card on screen: a click there only picks a sentence
    got = p.js("""const [c] = await __run(1, 3), n = J.seq(c).length, LISTED = """ + str(listed).lower() + """;
      const sent = () => __CALLS.filter((x) => x[0] === "line/choose").length;
      J.go(c, LISTED ? -1 : n - 1); if (LISTED) J.toggleList(); await __w(J.D14_MS + 200);
      const top = $("#stage").scrollTop, box = $("#stage").getBoundingClientRect(), r = { before: __on(c), at: __at().wi };
      for (const el of [...document.querySelectorAll("#stage .ln[data-li]")].reverse()) {
        const b = el.getBoundingClientRect(); if (b.top < box.top || b.bottom > box.bottom) continue;
        el.querySelector(".tx").click(); await __w(60); if (sent()) break; }
      await __w(J.D14_MS + 250);
      return Object.assign(r, { sent: sent(), ep: J.S.ep === c, now: __at().wi, on: __on(c), moved: $("#stage").scrollTop - top, n }); """)
    assert got["sent"] == 1 and got["ep"] and not got["before"] and got["on"] is False, got
    if not listed:
        assert got["now"] == got["at"] == got["n"] - 1, got


def test_a_refused_known_on_the_last_word_marks_neither(p):
    got = p.js("""const [a] = await __run(1, 2), r = {}, real = window.__J_FAKE_DOOR;
      window.__J_FAKE_DOOR = async (route, b) => { if (route === "words/mark") { await __w(30); return { ok: false, kind: "refused", error: "This word can't be marked." }; } return real(route, b); };
      J.go(a, J.seq(a).length - 1); await __w(80); const w = __at().word; __k(J.KEYS().known); await __w(20); r.at = [J.MARK.has(w), __on(a)]; await __w(150);
      r.after = [J.MARK.has(w), __on(a), __toast(), JSON.stringify(__D.pre)]; window.__J_FAKE_DOOR = real; return r;""")
    assert got["at"] == [True, True] and got["after"] == [False, False, "This word can't be marked.", "{}"], got


def test_list_marks_an_episode_he_scrolled_or_stepped_to_the_end_of_never_one_a_filter_made_short(p):
    # List: its end marks after one second there (D14). A list that fits the screen whole is all read (J-VIEW), but one
    # only a filter made short is not, till he moves on in it; nor an end card the page itself brought on screen
    got = p.js("""const [b, c] = await __run(2, 6), r = {}, stay = () => __w(J.D14_MS + 250), st = $("#stage");
      const inSight = () => { const e = $("#stage .lend").getBoundingClientRect(), s = st.getBoundingClientRect(); return st.scrollTop === 0 && (Math.min(e.bottom, s.bottom) - e.top) / e.height > .65; }, free = (i) => { const e = J.page.ep(i); return !e.watched && e.new && !e.pre.on && !e.pre.by; };
      J.toggleList(); J.go(b, 0); await __w(50); st.scrollTop = st.scrollHeight; await stay(); r.scrolled = [__on(b), /Pre-studied/.test(__toast())];
      // the filter key pressed in List: the list shortened to a word or two (or none) under him, its end in sight
      for (let i = 0; i < J.page.count(); i++) await J.loadEp(i);
      let one = -1, none = -1, f1 = 0;
      for (const f of [1, 2, 3]) { J.setFilter(f); for (let i = 0; i < J.page.count(); i++) { if (!free(i) || i === c) continue; const n = J.seq(i).length; if (n === 1 && J.page.ep(i).new > 2 && one < 0) { J.go(i, 0); if (inSight()) { one = i; f1 = f; } } if (!n && none < 0) none = i; } }
      r.found = [one >= 0, none >= 0];
      J.setFilter(0); J.go(one, 0); await __w(50); J.setFilter(f1); await __w(50); r.sight = inSight(); await stay(); r.short = __on(one);
      J.go(one, 0); await stay(); r.opened = __on(one);
      // back up in it, by key or wheel: no reading on; ↓ to its end is
      J.go(one, -1); await __w(50); __k("ArrowUp"); st.dispatchEvent(new WheelEvent("wheel", { deltaY: -100 })); await stay(); r.up = [J.S.ep === one, __on(one)];
      __k("ArrowDown"); await stay(); r.keys = __on(one);
      J.setFilter(0); J.go(none, 0); await __w(50); J.setFilter(3); if (J.seq(none).length) { J.setFilter(1); if (J.seq(none).length) J.setFilter(2); }
      await stay(); __k("ArrowUp"); J.go(none, 0); st.dispatchEvent(new WheelEvent("wheel", { deltaY: 100 })); await stay(); r.none = [J.seq(none).length, __on(none)];
      // the end card seen by ↑, then List
      J.setFilter(0); J.toggleList(); J.go(c, -1); await __w(30); r.end = __at().end; J.toggleList(); await stay(); r.toggled = [J.S.ep === c, __on(c)];
      // a little back up, the end card still in sight: no reading on; down again is
      const seen = () => { const e = $("#stage .lend").getBoundingClientRect(), s = st.getBoundingClientRect(); return (Math.min(e.bottom, s.bottom) - e.top) / e.height > .65; };
      st.scrollTop -= 40; await stay(); r.back = [seen(), __on(c)]; st.scrollTop += 30; await stay(); r.on = __on(c); return r;""")
    assert got["found"] == [True, True] and got["scrolled"] == [True, True], got
    assert got["sight"] and got["short"] is False and got["opened"] is False and got["up"] == [True, False] and got["keys"] is True, got
    assert got["none"] == [0, False] and got["end"] and got["toggled"] == [True, False], got
    assert got["back"] == [True, False] and got["on"] is True, got


def test_lists_end_card_buttons_go_on_from_the_end_to_the_episode_it_names(p):
    # the keys are on the card under the top edge, the end card below it: its Next names an episode and goes there (it
    # moved one word); its ↑ is its last word; ↓ on the end card goes where the card says too
    got = p.js("""const [a] = await __run(1, 3), r = {}, press = (act) => $(`#stage .lend [data-act="${act}"]`).click();
      const named = () => $("#stage .lend [data-act=next] .nt").textContent;
      J.toggleList(); J.go(a, 1); await __w(60); r.at = J.S.wi; r.name = named(); press("next"); await __w(60);
      r.next = [J.page.ep(J.S.ep).title, J.S.wi]; J.go(a, 0); await __w(60); press("prev"); await __w(60); r.back = [J.S.ep === a, J.S.wi === J.seq(a).length - 1, $("#stage .lc.cur").dataset.k];
      __k("ArrowDown"); await __w(30); __k("ArrowDown"); await __w(60); r.key = [J.page.ep(J.S.ep).title, J.S.wi]; r.on = __on(a); r.n = J.seq(a).length;
      // \u2191 at a first card: the end card of the one before, as in the word view
      __k("ArrowUp"); await __w(60); r.up = [J.S.ep === a, J.S.wi === r.n, __on(a)];
      // the one after it has nothing new: the card names the next with words, and that is where the button and the key go
      let z = -1; for (let i = 0; i + 1 < J.page.count() && z < 0; i++) { const e = J.page.ep(i), n = J.page.ep(i + 1); if (!e.watched && e.new && !n.watched && !n.new) z = i; }
      if (z >= 0) { await J.loadEp(z); J.go(z, 0); await __w(60); const name = named(); press("next"); await __w(60); const b = J.page.ep(J.S.ep).title; J.go(z, J.seq(z).length - 1); __k("ArrowDown"); await __w(30); __k("ArrowDown"); await __w(60); r.past = [name, b, J.page.ep(J.S.ep).title]; } return r;""")
    assert got["past"][1:] == [got["past"][0]] * 2, got
    assert got["at"] == 1 and got["next"] == [got["name"], 0] and got["key"] == [got["name"], 0], got
    assert got["back"] == [True, True, str(got["n"] - 1)] and got["on"] is False and got["up"] == [True, True, False], got


def test_every_word_starts_at_its_top_and_the_end_card_says_marked_known(p):
    # scrolled down a long word, then on: the next one began halfway down (its meaning beside it too)
    got = p.js("""const [a] = await __run(1, 6), r = {}, st = $("#stage"), desk = $("#desk"), css = document.createElement("style");
      css.textContent = "#stage > *, #meaning { min-height: 3000px }"; document.head.append(css); J.go(a, 0); await __w(30);
      const down = () => { st.scrollTop = 700; desk.scrollTop = 500; return st.scrollTop === 700 && desk.scrollTop === 500; }, top = () => [st.scrollTop, desk.scrollTop];
      r.can = down(); __k("ArrowDown"); await __w(40); r.step = top(); down(); __k("ArrowUp"); await __w(40); r.up = top();
      down(); __k(J.KEYS().known); await __w(80); r.known = top(); down(); $("#toast button").click(); await __w(60); r.undo = top();
      down(); __k("PageDown"); await __w(60); r.page = top(); J.go(a, 2); await __w(30); down(); J.setOrder("freq"); await __w(40); r.order = st.scrollTop;
      // the same word drawn again (a line chosen, a mark read back) stays where he had scrolled
      down(); J.drawWord(); await __w(40); r.same = top(); css.remove();
      J.setOrder("meet"); J.go(a, 0); __k(J.KEYS().known); await __w(80); J.go(a, -1); await __w(30); r.left = $("#stage [data-left]").textContent; return r;""")
    assert got["can"] and all(got[k] == [0, 0] for k in ("step", "up", "known", "undo", "page")) and got["order"] == 0, got
    assert got["same"] == [700, 500], got
    assert got["left"].startswith("✓ 1 marked known · "), got


def test_a_reload_on_an_end_card_marks_nothing(p):
    a = p.js("""const [a, b] = await __run(2, 2); J.go(b, 0); __k("ArrowUp"); await __w(450); return [J.S.ep, __at().end];""")
    p.open()
    got = p.js("await __w(J.D14_MS + 200); return [J.S.ep, __at().end, __on(J.S.ep), __CALLS.filter((x) => x[0] === 'episode/prestudied').length];")
    assert a[1] is True and got == [a[0], True, False, 0], (a, got)


# ---- 2. his place ------------------------------------------------------------------------------------------------- #
def _closed_up(parts, ep, n, gone=None):
    """The next Generate's page: the episode's first `n` words moved to its end (learned words leave the front of the
    list the same way), and the word at `gone` replaced by one the episode didn't hold."""
    new = copy.deepcopy(parts)
    e = new["head"]["eps"][ep]
    for c in new["chunks"]:
        if c["w0"] <= e[8] < c["w0"] + len(c["w"]):
            o = e[8] - c["w0"]
            own = c["w"][o:o + e[7]]
            if gone is not None:
                held = {w[0] for w in own}
                other = next(w for w in c["w"] if w[0] not in held)
                own[gone] = other[:5] + own[gone][5:]
            c["w"][o:o + e[7]] = own[n:] + own[:n]
    new["head"]["stamp"] = "1763786400000"
    return new


@pytest.mark.parametrize("listed", [False, True])
def test_the_next_generate_opens_on_the_word_he_left(p, listed):
    left = p.js("const [a] = await __run(1, 8); J.go(a, 5); " + ("J.toggleList(); " if listed else "") + "await __w(500); return __at();")
    p.write(_closed_up(p.parts, left["ep"], 2))
    p.open()
    now = p.js("""await __w(150); const el = $("#stage .lc.cur"), r = Object.assign(__at(), { top: el ? Math.round(el.getBoundingClientRect().top - $("#stage").getBoundingClientRect().top) : null }); return r;""")
    assert (now["ep"], now["word"], now["wi"]) == (left["ep"], left["word"], 3), (left, now)
    if listed:
        assert 0 <= now["top"] < 120, ("List opens at that word's card", now)


def test_list_stays_at_his_word_while_the_cards_above_change_till_he_moves(p):
    # marks read back while he is there: a card above shrinks or grows, his stays under his eyes; once he has scrolled
    # himself the page never pulls him back
    got = p.js("""const [a] = await __run(1, 8), r = {}, st = $("#stage"), top = () => Math.round($("#stage .lc.cur").getBoundingClientRect().top - st.getBoundingClientRect().top), css = document.createElement("style");
      css.textContent = "#stage { overflow-anchor: none } #stage .lc:has([data-act=known].lit) { padding-bottom: 150px }"; document.head.append(css);
      J.toggleList(); J.go(a, 4); await __w(80); r.was = top(); const h = $("#stage .lc").offsetHeight;
      J.MARK.set(J.wordNow(J.seq(a)[0])[0], "known"); J.redrawMarks(); await __w(60); r.grew = $("#stage .lc").offsetHeight - h; r.now = [J.S.wi, top()];
      st.scrollTop += 60; await __w(60); const at = st.scrollTop; J.MARK.clear(); J.redrawMarks(); await __w(60); r.moved = st.scrollTop === at; css.remove(); return r;""")
    assert got["grew"] > 100 and got["now"] == [4, got["was"]] and got["moved"] is True, got


def test_a_word_gone_from_the_list_leaves_the_number_and_never_the_end_card(p):
    left = p.js("const [a] = await __run(1, 8); J.go(a, 5); await __w(500); return __at();")
    p.write(_closed_up(p.parts, left["ep"], 0, gone=5))
    p.open()
    now = p.js("return __at();")
    assert (now["ep"], now["wi"]) == (left["ep"], 5) and now["word"] != left["word"], (left, now)
    # a much shorter list since (the number past its end): its last word; left on the end card: the end card
    p.js("J.go(%d, J.seq(%d).length); await __w(450); return 1;" % (left["ep"], left["ep"]))
    p.open()
    assert p.js("return __at();")["end"] is True
    old = json.dumps({"id": 1000 + left["ep"], "name": None, "wi": 900, "so": "meet", "order": "meet", "filter": 0, "open": {}})
    p.js("localStorage.setItem(Object.keys(localStorage).find((k) => /journey_view/.test(k)), %s); return 1;" % json.dumps(old))
    p.open()
    now = p.js("return Object.assign(__at(), { n: J.seq(J.S.ep).length });")
    assert (now["ep"], now["wi"], now["end"]) == (left["ep"], now["n"] - 1, False), now


def test_another_order_and_the_filter_keep_him_on_his_word(p):
    got = p.js("""const [a] = await __run(1, 8), r = {}; J.go(a, 4); await __w(30); const w = __at().word; r.w = w;
      J.setOrder("freq"); r.freq = __at().word; J.setOrder("meet"); r.meet = [__at().word, J.S.wi];
      r.round = []; for (let k = 0; k < 4; k++) { __k(J.KEYS().filter); await __w(10); r.round.push([J.S.filter, __at().word, J.seq(a).length]); }
      // a word the filter leaves out: the next one it shows, never the end card while it shows any; back with the filter off
      const ids = J.seq(a), all = ids.map((id) => J.wordNow(id)); r.next = [];
      for (let k = 0; k < ids.length; k++) for (const [f, bit] of [[1, 1], [2, 2], [3, 4]]) { J.setFilter(0); J.go(a, k); J.setFilter(f); const s = J.seq(a), want = !s.length ? null : s.find((id) => id >= ids[k]) ?? s[s.length - 1]; if (J.curWordId() !== (want == null ? null : want)) r.next.push([k, f, J.curWordId(), want]); J.setFilter(0); if (J.curWordId() !== ids[k]) r.next.push(["back", k, f, J.curWordId(), ids[k]]); }
      // moved on since: the filter off keeps the word he moved to
      const f = [1, 2, 3].find((f) => { J.setFilter(f); const n = J.seq(a).length; J.setFilter(0); return n >= 2 && J.seq(a)[0] !== undefined; });
      if (f) { J.go(a, 0); J.setFilter(f); J.go(a, 1); const at = __at().word; J.setFilter(0); r.moved = at === __at().word; } else r.moved = true;
      // on the end card: he stays at the end
      J.go(a, ids.length); J.setOrder("freq"); r.end = __at().end; J.setFilter(1); J.setFilter(0); r.end2 = __at().end;
      // an episode the filter showed none of: the filter off starts it, never its end card
      J.setFilter(3); let none = -1; for (let i = 0; i < J.page.count() && none < 0; i++) { await J.loadEp(i); const e = J.page.ep(i); if (!e.watched && e.new && !J.seq(i).length) none = i; }
      J.go(none, 0); J.setFilter(0); r.none = __at().wi; return r;""")
    assert got["freq"] == got["w"] and got["meet"] == [got["w"], 4], got
    assert got["round"][-1][:2] == [0, got["w"]], got
    assert got["next"] == [] and got["moved"] is True, got
    assert got["end"] is True and got["end2"] is True and got["none"] == 0, got


def test_undo_of_known_goes_back_to_the_word(p):
    got = p.js("""const [a] = await __run(1, 6), r = {}; const known = () => __k(J.KEYS().known), undo = async () => { $("#toast button").click(); r.now = __at().word; await __w(60); };
      J.go(a, 2); await __w(30); r.w = __at().word; known(); await __w(60); await undo(); r.back = [r.now, __at().word, J.MARK.has(r.w)];
      // two presses, one Undo: the second word
      known(); known(); await __w(60); const second = J.wordNow(J.seq(a)[3])[0]; await undo(); r.two = [__at().word === second, J.MARK.has(r.w), J.MARK.has(second)];
      // he went on since: the mark goes, he stays
      J.go(a, 1); known(); await __w(60); __k("ArrowDown"); const on = __at().word; await undo(); r.on = __at().word === on;
      // List: the key's own step back too
      J.toggleList(); J.go(a, 4); await __w(80); r.lw = __at().word; known(); await __w(80); await undo(); r.list = [__at().word === r.lw, J.MARK.has(r.lw)]; return r;""")
    assert got["back"] == [got["w"], got["w"], False], got          # there at the press, before the answer
    assert got["two"] == [True, True, False], got
    assert got["on"] is True and got["list"] == [True, False], got
