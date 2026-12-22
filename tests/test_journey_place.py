"""J-PLACE: what a move through the journey may write, and where it leaves the learner — the app's own page in headless
Edge on the fixture's real words (ja + zh), with a stand-in door that keeps its state across a reload.

1. **An episode is pre-studied once it was read to its end**: forward, past its last word, at a reading pace (that word,
   or the end card after it, on screen one full second; ✓ / ⊘ on that word is reading it). Never by landing on an end
   card: ↑ from the next episode's first word, a turned page, a filter that empties or shortens the list, ↓ held or
   tapped through short chapters, List opened with its end in sight, a reload. A mark made this way says so, with Undo.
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
      case "hello": return { ok: true, version: 1, library: h.library, routes: ["words/mark", "words/undo", "episode/prestudied", "episode/undo", "episode/seen"] };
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
      r.at = __at(); await __w(J.D14_MS + 200); r.letGo = run.filter(__on); r.sent = __CALLS.filter((x) => x[0] === "episode/prestudied").length; return r;""")
    assert got["held"] == [True, []] and got["tapped"] == [True, []], got
    assert got["at"]["end"] and got["letGo"] == [] and got["sent"] == 0, got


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


def test_a_quick_last_word_counts_once_its_end_card_stays_a_second(p):
    got = p.js("""const [a, b] = await __run(2, 2), r = {};
      J.go(a, J.seq(a).length - 1); await __w(100); __k("ArrowDown"); await __w(100); r.soon = __on(a); await __w(J.D14_MS); r.after = [__on(a), /Pre-studied/.test(__toast())];
      // left before its second: the time starts again
      J.go(b, J.seq(b).length - 1); await __w(100); __k("ArrowDown"); await __w(600); __k("ArrowUp"); __k("ArrowDown"); await __w(600); r.left = __on(b);
      J.go(a, 0); await __w(J.D14_MS); r.gone = __on(b); return r;""")
    assert got["soon"] is False and got["after"] == [True, True], got
    assert got["left"] is False and got["gone"] is False, got


def test_known_on_the_last_word_is_one_press_with_one_undo(p):
    # ✓ on the last word marks the word and ends the episode: one toast names both, its Undo takes both back, and he is
    # on that word again
    got = p.js("""const [a] = await __run(1, 2), r = {}; J.go(a, J.seq(a).length - 1); await __w(100); r.was = __at();
      __k(J.KEYS().known); await __w(80); r.now = [__at().end, __on(a), __toast()]; $("#toast button").click(); await __w(80);
      r.back = __at(); r.on = __on(a); r.mark = J.MARK.has(r.was.word); r.kept = [JSON.stringify(__D.marks), JSON.stringify(__D.pre)]; return r;""")
    assert got["now"][:2] == [True, True], got
    assert "✓ Known" in got["now"][2] and "✧ Pre-studied" in got["now"][2], got
    assert got["back"] == got["was"] and got["on"] is False and got["mark"] is False, got
    assert got["kept"] == ["{}", "{}"], got


def test_a_list_whose_end_is_already_in_sight_was_not_read(p):
    # List: its end marks after one second there (D14) — reached by going down, not already in sight as the list opens
    got = p.js("""const [a] = await __run(1, 1, 2), [b] = await __run(1, 6), r = {}, stay = () => __w(J.D14_MS + 250), st = $("#stage");
      J.toggleList(); J.go(a, 0); await stay(); r.opened = __on(a); r.fits = $("#stage .lend").getBoundingClientRect().top < innerHeight;
      J.go(b, 0); await __w(50); st.scrollTop = st.scrollHeight; await stay(); r.scrolled = [__on(b), /Pre-studied/.test(__toast())];
      // ↓ past the last word of a list that fits: he went there
      J.go(a, 0); await __w(50); for (let k = 0; k < J.seq(a).length; k++) __k("ArrowDown"); await stay(); r.keys = __on(a);
      // a filter on, nothing left of it: never
      J.setFilter(3); let none = -1; for (let i = 0; i < J.page.count() && none < 0; i++) { await J.loadEp(i); const e = J.page.ep(i); if (!e.watched && e.new && !e.pre.on && !e.pre.by && !J.seq(i).length) none = i; }
      J.go(none, 0); await stay(); __k("ArrowDown"); await __w(50); r.none = __on(none);
      // the end card seen by ↑, then List
      J.setFilter(0); J.toggleList(); const [x, y] = await __run(2, 3); J.go(y, 0); __k("ArrowUp"); await __w(30); J.toggleList(); await stay(); r.toggled = [J.S.ep === x, __on(x)]; return r;""")
    assert got["fits"] and got["opened"] is False, got
    assert got["scrolled"] == [True, True] and got["keys"] is True, got
    assert got["none"] is False and got["toggled"] == [True, False], got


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
