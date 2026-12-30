"""The List view of a long episode (120 words): it lays out what is near the screen, and still goes to the very card.

What a wrong answer costs: *back to my word* landing beside the word, or List quietly making another card the word (the
keys, ⇄ and ✓ then act on that one). Cards not laid out yet have a guessed height, so each place is tried far from any
card seen before. The real page in headless Edge on the fixture's real words, ja and zh.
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

WALK = """(async () => { const J = window.__J, st = document.getElementById("stage"), out = [];
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const E = [...Array(J.page.count()).keys()].find((i) => !J.page.ep(i).watched && J.page.ep(i).new >= 100);
  await J.loadEp(E); const n = J.seq(E).length;
  const look = async (what, wi) => { await wait(350);          // (its frames: a guessed height made real would move it here)
    const c = st.querySelector(`.lc[data-k="${wi}"]`), top = Math.round(c.getBoundingClientRect().top - st.getBoundingClientRect().top);
    out.push({ what, wi, now: J.S.wi, top, end: st.scrollHeight - st.clientHeight - st.scrollTop < 2, h: st.clientHeight, cur: c.classList.contains("cur") }); };
  J.go(E, 0); J.toggleList(); await look("opened at the first word", 0);
  const waiting = st.querySelectorAll(".lc.far").length, cards = st.querySelectorAll(".lc").length;
  J.go(E, 70); await look("sent to a word far down", 70);
  J.go(E, n - 2); await look("sent near the end", n - 2);
  J.go(E, 5); await look("back up", 5);
  J.toggleList(); J.go(E, 88); await wait(50); J.toggleList(); await look("List opened at a word far down", 88);
  J.go(E, 0); await wait(100); st.scrollTop = st.scrollHeight * 0.6; await wait(350);     // his own scroll, over cards never laid out
  const mine = J.S.wi; await look("scrolled there himself: the card at the top is the word", mine);
  const at = () => { const c = st.querySelector(`.lc[data-k="${mine}"]`); return Math.round(c.getBoundingClientRect().top - st.getBoundingClientRect().top); };
  const was = at(); J.MARK.set("—", "known"); st.__h = null; J.drawWord(); await wait(350);                                // drawn again under him
  out.push({ what: "scrolled, then drawn again: his place stays", wi: mine, now: J.S.wi, cur: Math.abs(at() - was) <= 1, was, is: at() });
  J.step(1); await look("a step on from there", mine + 1);
  J.go(E, 20); await look("back to his word after it", 20);
  return { n, cards, waiting, out }; })()"""


# (cards of about half the guessed height, near it, and more; `helps`: Edge holds the place itself when a guess turns real
# — switched off, the page alone must, as in a browser that doesn't)
@pytest.mark.parametrize("lang, sentences, helps", [("ja", 1, False), ("ja", 8, False), ("zh", 3, False), ("ja", 1, True)])
def test_a_long_list_waits_for_what_is_far_and_still_goes_to_the_very_card(tmp_path, lang, sentences, helps):
    from journey_page_edge import Edge
    path = os.path.join(str(tmp_path), "long.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(lang, 6, words_per_ep=120, sentences=sentences)))
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"), seconds=30), e.errors()
        if not helps:
            e.evaluate("document.getElementById('stage').style.overflowAnchor = 'none'")
        got = e.evaluate(WALK)
        assert not e.errors(), e.errors()
    assert got["cards"] >= 100 and got["waiting"] > 80, got
    for x in got["out"]:                       # (the first word: the list's own top, its heading above it)
        assert x["now"] == x["wi"] and x["cur"], json.dumps(x, ensure_ascii=False)
        assert x["what"].startswith("scrolled") or abs(x["top"]) <= 1 or not x["wi"] and x["top"] < 60 or x["end"] and 0 < x["top"] < x["h"], json.dumps(x, ensure_ascii=False)
