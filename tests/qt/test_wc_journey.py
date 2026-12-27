"""Work counts on the journey page (COUNT-PAGES, 2026-12-22; the rules in `tests/qt/work_counts.py`), in headless Edge:
what one open, one press and one scroll notch cost it in nodes redrawn (put down to the page's named regions, `data-r`)
and in requests to Surasura's door. What a wrong answer would cost a learner: a page that redraws its whole list on each
↓, or asks Surasura the same thing twice while they wait for one word.

The self-checks (`journey_page_selftest.js`) hold each press to its regions by name; here the page is counted as the
window's other screens are: its open and its scroll too, and every request by its address and its body (R6).
"""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import journey_page_fixture as fx  # noqa: E402
from journey_page_edge import Edge, find_edge  # noqa: E402

pytest.importorskip("PyQt6")
from tests.qt import work_counts as wc  # noqa: E402

pytestmark = pytest.mark.skipif(not find_edge(), reason="Edge isn't installed")

# the door answers at once and keeps what it was asked; the redrawn nodes are read from one observer
HOOK = """
window.__ASKED = [];
// Edge's own focus comes when it likes after an input: held back while a test makes its own (first here, so heard first)
for (const [on, kind] of [[window, "focus"], [document, "visibilitychange"]])
  on.addEventListener(kind, (x) => { if (window.__ONLY_MADE && x.isTrusted) x.stopImmediatePropagation(); });
window.__J_FAKE_DOOR = async (route, body) => {
  window.__ASKED.push(JSON.stringify([route, Object.assign({}, body, {at: 0})]));
  const h = window.__J.page.head;
  if (route === "hello") return { ok: true, version: 1, lang: h.lang, library: h.library, render_stamp: Number(h.stamp),
    routes: ["words/mark", "words/undo", "episode/seen", "settings/set"] };
  if (route === "state") return { ok: true, at: Date.now(), swaps: [], chosen: [] };
  if (route === "words/mark") return { ok: true, done: body.marks.length, undo_id: "s.1", stale: [] };
  return { ok: true };
};
window.__watch = () => {
  const o = window.__obs = window.__obs || new MutationObserver(() => {});
  o.takeRecords(); window.__recs = []; window.__ASKED.length = 0;
  if (!window.__on) { window.__on = new MutationObserver((l) => window.__recs.push(...l));
    window.__on.observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true }); }
  window.__on.takeRecords();
};
window.__counted = async () => {
  for (let k = 0; k < 6; k++) await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)));
  window.__recs.push(...window.__on.takeRecords());
  const out = {};
  for (const r of window.__recs) {
    let n = r.target.nodeType === 1 ? r.target : r.target.parentNode;
    while (n && !(n.dataset && n.dataset.r)) n = n.parentNode;
    const at = n ? n.dataset.r : "page";
    out[at] = (out[at] || 0) + (r.type === "childList" ? r.addedNodes.length + r.removedNodes.length : 1);
  }
  return { nodes: out, asked: [...window.__ASKED] };
};
"""


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("wc_journey") / "journey.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build("ja", 200), extra_js=HOOK))
    with Edge(1280, 420) as e:
        yield e, "file:///" + path.replace("\\", "/")


def _once(asked):
    assert len(set(asked)) == len(asked), f"asked twice: {sorted(a for a in asked if asked.count(a) > 1)}"


@wc.counts("templates/journey/page.html", "open", "press", "scroll")
def test_the_journey_page_opens_presses_and_scrolls_redrawing_and_asking_only_what_moved(page):
    e, url = page
    assert e.open(url, seconds=60), e.errors()
    assert e.open_wait("window.__ASKED.length >= 2"), "the page never asked Surasura for its state"
    asked = e.evaluate("(async () => { await new Promise((r) => setTimeout(r, 300)); return [...window.__ASKED]; })()")
    _once(asked)
    assert sorted(json.loads(a)[0] for a in asked) == ["hello", "state"], asked
    wc.saw("templates/journey/page.html", "open")

    word = "document.querySelector('[data-r=\"acts\"]').dataset.w"
    e.evaluate("(async () => { const J = window.__J; await J.loadEp(J.S.ep); })()")
    before = e.evaluate(word)
    e.evaluate("(async () => { window.__watch(); window.__J.step(1); })()")
    down = e.evaluate("window.__counted()")
    assert e.evaluate(word) != before and down["nodes"].get("word"), (before, down)      # (it did step)
    assert set(down["nodes"]) <= {"word", "meaning", "more", "desk", "rail-words"}, down
    assert down["nodes"].get("rail-words", 0) <= 2, down       # the row left and the row reached, never the list
    _once(down["asked"])
    e.evaluate("(async () => { window.__watch(); document.querySelector('[data-act=\"known\"]').click(); })()")
    known = e.evaluate("window.__counted()")
    assert [json.loads(a)[0] for a in known["asked"]].count("words/mark") == 1, known
    assert 0 < known["nodes"].get("rail-words", 0) <= 4, known
    _once(known["asked"])
    wc.saw("templates/journey/page.html", "press")

    e.call("Emulation.setDeviceMetricsOverride", width=1280, height=300, deviceScaleFactor=1, mobile=False)
    # (a word whose page is longer than the window: which word stands first is the fixture's)
    e.evaluate("""(async () => { const J = window.__J, st = document.querySelector("#stage"), n = J.seq(J.S.ep).length;
      for (let i = 0; i < n && st.scrollHeight <= st.clientHeight + 10; i++) { J.go(J.S.ep, i); await new Promise((r) => setTimeout(r, 40)); } })()""")
    box = e.evaluate("""(() => { const all = [...document.querySelectorAll('*')].filter((n) =>
      n.scrollHeight > n.clientHeight + 10 && /auto|scroll/.test(getComputedStyle(n).overflowY) && n.clientHeight > 60);
      const n = all.sort((a, b) => b.clientWidth - a.clientWidth)[0]; window.__box = n; if (!n) return null;
      const r = n.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2, n.scrollTop]; })()""")
    assert box, "nothing on the page scrolls at 300 px"
    # (the first real input gives the page the focus, and a page come back to asks Surasura for its state: not the notch's)
    e.call("Input.dispatchMouseEvent", type="mouseMoved", x=box[0], y=box[1])
    e.evaluate("window.__counted()")
    e.evaluate("window.__watch()")
    e.call("Input.dispatchMouseEvent", type="mouseWheel", x=box[0], y=box[1], deltaX=0, deltaY=120)
    assert e.open_wait(f"window.__box.scrollTop > {box[2]}"), "the wheel turned nothing"
    turned = e.evaluate("window.__counted()")
    assert turned == {"nodes": {}, "asked": []}, turned
    wc.saw("templates/journey/page.html", "scroll")
    assert not e.errors(), e.errors()


COME_BACK = """(async () => { window.__watch(); const J = window.__J, was = J.D.heard;
  window.dispatchEvent(new Event("focus")); document.dispatchEvent(new Event("visibilitychange"));
  for (let k = 0; k < 200 && J.D.heard === was; k++) await new Promise((r) => setTimeout(r, 5)); })()"""


def test_a_tab_come_back_to_asks_surasura_once_and_the_next_time_again(page):
    """A browser says both *focus* and *visibilitychange* as its tab is come back to: one hello, one state, not two of
    each. The next time asks again (what changed in Surasura meanwhile is shown), after an answer that failed too."""
    e, url = page
    assert e.open("about:blank", "location.href === 'about:blank'")     # (its own opening's ask is another page's)
    assert e.open(url, seconds=60), e.errors()
    assert e.open_wait("window.__J.D.heard > 0"), "the page never heard from Surasura"
    e.evaluate("window.__ONLY_MADE = true")
    asked = []
    for _ in range(2):
        e.evaluate(COME_BACK)
        asked.append(sorted(json.loads(a)[0] for a in e.evaluate("window.__counted()")["asked"]))
    assert asked == [["hello", "state"]] * 2, asked
    e.evaluate("window.__DOOR = window.__J_FAKE_DOOR; window.__J_FAKE_DOOR = async () => { throw new Error('gone'); }; 0")
    e.evaluate("(async () => { try { await window.__J.hello(); } catch (x) {} window.__J_FAKE_DOOR = window.__DOOR; })()")
    e.evaluate(COME_BACK)
    again = sorted(json.loads(a)[0] for a in e.evaluate("window.__counted()")["asked"])
    assert again == ["hello", "state"], again
