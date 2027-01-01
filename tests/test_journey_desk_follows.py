"""List view: everything beside the list, and every key, is about the lit word.

What a wrong answer costs: a learner reads the meaning of another word than the one lit (喧嘩 lit, 不通 explained), or a key
opens another word. Scrolled, the panel is drawn once, when the scroll rests: never for the words passed by. The real page
in headless Edge on the fixture's real words, ja and zh; `drawDesk` drawn again must change nothing.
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

WALK = """(async () => { const J = window.__J, $ = (s) => document.querySelector(s), st = $("#stage"), out = [], calls = [];
  const wait = (ms) => new Promise((r) => setTimeout(r, ms)), frame = () => new Promise((r) => requestAnimationFrame(r));
  const key = (k) => document.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }));
  window.__J_FAKE_DOOR = async (route, b) => { calls.push([route, b]);
    return route === "hello" ? { ok: true, v: 1, library: null, routes: ["words/mark", "words/undo", "swap/queue", "card/make", "line/choose"] } : { ok: true, at: Date.now(), marks: {}, swaps: [], chosen: [] }; };
  await J.hello();
  const E = [...Array(J.page.count()).keys()].find((i) => !J.page.ep(i).watched && J.page.ep(i).new >= 100);
  await J.loadEp(E); await J.blob("meanings"); await J.blob("kanji");
  if (!J.S.open.meaning) J.toggleMeaning();
  J.go(E, 0); if (!J.S.list) J.toggleList(); await wait(300);
  const desk = () => $("#meaning").innerHTML + "|" + $("#more").innerHTML + "|" + $("#desk").classList.contains("idle");
  const lit = () => { const c = st.querySelector(".lc.cur"); return c && c.querySelector(".w").textContent; };
  let last = desk();
  const look = (what) => { const shown = desk(), wi = J.S.wi, id = J.curWordId(), w = id == null ? null : J.wordNow(id);
    J.drawDesk();                                          // what it says of the word the page is on
    out.push({ what, wi, lit: lit(), word: w && (w[1] || w[0]), right: desk() === shown, moved: shown !== last }); last = desk(); };
  // (a busy PC draws its next frame, and with it the scroll, late: the frames first, then the rest)
  const lag = [], rest = async () => { const t = performance.now(); for (let n = 0; n < 3; n++) await frame(); lag.push(Math.round(performance.now() - t)); await wait(350); };
  for (const f of [.6, .2, .85]) { st.scrollTop = st.scrollHeight * f; await rest(); look("scrolled to " + f); }
  J.go(E, 40); await wait(200); last = desk();
  key("ArrowDown"); look("↓"); key("ArrowUp"); look("↑");
  st.querySelector(`.lc[data-k="42"] .wrow`).click(); look("a press on another card");
  key("q"); look("✓, on to the next"); $("#toast button") && $("#toast button").click(); await wait(100); look("its Undo");
  // a move between the scroll and its rest: what is drawn late is the word lit now
  J.go(E, 10); await wait(200); st.scrollTop += 900; await frame(); await frame(); key("ArrowDown"); const at = J.S.wi; look("↓ before the scroll rests"); await wait(400);
  look("…and after it"); const stays = J.S.wi === at;
  // a long scroll, a card or more a frame
  J.go(E, 0); await wait(300); let draws = 0, slow = 0, t = performance.now(); const passed = new Set(), eye = new MutationObserver(() => draws++); eye.observe($("#meaning"), { childList: true });
  for (let n = 0; n < 40; n++) { st.scrollTop += 300; await frame(); passed.add(J.S.wi); const u = performance.now(); slow += u - t > 100; t = u; }
  await rest(); eye.disconnect(); look("a long scroll");
  // the keys, pressed in the frame the scroll lit a word in
  const keys = {};
  for (const k of ["q", "w", "e", "\\\\"]) {
    J.go(E, 5); await wait(150); st.scrollTop += 1500; await frame(); await frame();
    const word = J.wordNow((J.seq(E) || [])[Number(st.querySelector(".lc.cur").dataset.k)])[0], n = calls.length; let href = null;
    const stop = (e) => { const a = e.target.closest("a"); if (a) { href = decodeURIComponent(a.href); e.preventDefault(); e.stopPropagation(); } };
    document.addEventListener("click", stop, true); key(k); await wait(60); document.removeEventListener("click", stop, true);
    const c = calls.slice(n).find(([r]) => ["words/mark", "swap/queue", "card/make"].includes(r));
    keys[k] = [word, c ? c[1].word || c[1].marks[0].word : href && href.split("/search/")[1].split("?")[0], J.S.wi];
  }
  const s = J.seq(E).length; J.go(E, s - 1); await wait(200); key("ArrowDown"); await wait(100); look("the end card");
  return { out, stays, draws, slow, lag, passed: passed.size, keys, idle: $("#desk").classList.contains("idle") }; })()"""


BACK = """(async () => { const J = window.__J, $ = (s) => document.querySelector(s), st = $("#stage"), calls = [], out = [];
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const key = (k) => document.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }));
  window.__J_FAKE_DOOR = async (route, b) => { calls.push([route, b]);
    return route === "hello" ? { ok: true, v: 1, library: null, routes: ["words/mark", "words/undo"] } : { ok: true, at: Date.now(), marks: {}, swaps: [], chosen: [] }; };
  await J.hello();
  const E = [...Array(J.page.count()).keys()].find((i) => !J.page.ep(i).watched && J.page.ep(i).new >= 100), ids = J.seq(E) || (await J.loadEp(E), J.seq(E));
  const look = (what) => { const on = st.querySelectorAll(".lc.cur"), w = J.wordNow(J.curWordId());
    out.push({ what, lit: [...on].map((c) => c.querySelector(".w").textContent), word: w[1] || w[0], rail: $("#rail .rw.cur") && Number($("#rail .rw.cur").dataset.id) === J.curWordId() }); };
  J.go(E, 0); if (!J.S.list) J.toggleList(); await wait(200);
  for (const down of [1, 3]) {                             // ↓ away from the word drawn first, then that word in the side list
    for (let n = 0; n < down; n++) key("ArrowDown"); look("↓ × " + down);
    $(`#rail .rw[data-id="${J.seq(E)[0]}"]`).click(); await wait(120); look("the first word, pressed in the side list");
  }
  key("ArrowDown"); $(`#rail .rw[data-id="${J.seq(E)[0]}"]`).click(); await wait(120);
  const lit = st.querySelector(".lc.cur"), at = lit && Number(lit.dataset.k); key("q"); await wait(80);
  const m = calls.find(([r]) => r === "words/mark");
  return { out, lit: at == null ? null : J.wordNow(J.seq(E)[at])[0], marked: m && m[1].marks[0].word }; })()"""


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_word_pressed_in_the_side_list_is_the_lit_one_and_the_one_known_marks(tmp_path, lang):
    # ↓ to the second word, then the first pressed in the side list: the light stayed on the second, ✓ (Q) marked the first
    from journey_page_edge import Edge
    path = os.path.join(str(tmp_path), "back.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(lang, 6, words_per_ep=120, sentences=1)))
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"), seconds=30), e.errors()
        got = e.evaluate(BACK)
        assert not e.errors(), e.errors()
    told = json.dumps(got, ensure_ascii=False, indent=1)
    for x in got["out"]:
        assert x["lit"] == [x["word"]] and x["rail"], (x, told)
    assert got["marked"] and got["marked"] == got["lit"], told


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_list_views_meaning_and_keys_are_the_lit_words(tmp_path, lang):
    from journey_page_edge import Edge
    path = os.path.join(str(tmp_path), "follows.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(lang, 6, words_per_ep=120, sentences=1)))
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"), seconds=30), e.errors()
        got = e.evaluate(WALK)
        assert not e.errors(), e.errors()
    told = json.dumps(got, ensure_ascii=False, indent=1)
    for x in got["out"]:
        assert x["right"] and (x["word"] is None or x["lit"] == x["word"]), (x, told)
    assert sum(x["moved"] for x in got["out"]) >= 8, told    # (it did change: words of one meaning prove nothing)
    assert got["stays"] and got["idle"], told
    assert got["passed"] >= 20 and 1 <= got["draws"] <= 1 + got["slow"], told    # once, at rest (a frame that hung is one too)
    for k, (lit, acted, _wi) in got["keys"].items():
        if k == "\\" and lang == "zh":                       # (⌕ is Japanese only)
            continue
        assert acted == lit, (k, told)
