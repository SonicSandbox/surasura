"""J-FIND: where the journey's search and its way back (↩) leave the learner — the app's own page in headless Edge on
the fixture's real words (ja + zh), with J-PLACE's stand-in door.

What a wrong answer would cost: a jump that marks an episode he never read (Connect then makes its cards), a sentence
chosen for a card because he only looked at it, and a ↩ that lands beside the word he left because the list was ordered,
filtered or made again meanwhile. His place is J-PLACE's word, never a number of the search's own.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from journey_page_edge import find_edge  # noqa: E402
from test_journey_place import _closed_up, p, shared  # noqa: E402,F401  (its page and its door)

pytestmark = pytest.mark.skipif(not find_edge(), reason="Edge isn't installed")

SENT = "__CALLS.filter((x) => x[0] === 'episode/prestudied' || x[0] === 'line/choose').map((x) => x[0])"


def test_a_jump_by_the_search_or_the_way_back_never_marks_an_episode(p):  # noqa: F811
    # a short List has its end in sight as it opens, and that second marks it (J-VIEW): never when the search, or the ↩,
    # brought him there; once he goes on in it himself it counts
    got = p.js("""const st = $("#stage"), r = {}, stay = () => __w(J.D14_MS + 250), [far] = await __run(1, 6);
      const inSight = () => { const e = $("#stage .lend").getBoundingClientRect(), s = st.getBoundingClientRect(); return st.scrollTop === 0 && (Math.min(e.bottom, s.bottom) - e.top) / e.height > .65; };
      const css = document.createElement("style"); css.textContent = "#stage .lc { max-height: 60px; min-height: 0; overflow: hidden }"; document.head.append(css);
      let one = -1; J.toggleList();
      for (let i = 0; i < J.page.count() && one < 0; i++) { const e = J.page.ep(i); if (e.watched || !e.new || e.new > 3 || e.pre.on || e.pre.by || i === far) continue; await J.loadEp(i); J.go(i, 0); if (inSight()) one = i; }
      r.found = one >= 0; J.go(far, 2); await __w(60);
      await J.jumpTo(J.seq(one)[0]); r.sight = inSight(); await stay(); J.redrawMarks(); J.drawWord(); await stay(); r.jump = [J.S.ep === one, __on(one)];
      await J.loadEp(far); await J.jumpTo(J.seq(far)[1]); await J.goBack(); J.go(one, 0); J.S.back = null; await __w(30);
      await J.jumpTo(J.seq(far)[1]); await __w(30); await J.goBack(); await stay(); r.back = [J.S.ep === one, __on(one)]; r.sent = %s;
      __k("ArrowDown"); await stay(); r.on = __on(one); css.remove();
      // the word view: onto an episode's last word, and staying there
      J.toggleList(); J.go(far, 0); const [b] = await __run(1, 4, 5); await J.jumpTo(J.seq(b)[J.seq(b).length - 1]); await stay(); r.last = [__at().end, __on(b)]; return r;""" % SENT)
    assert got["found"] and got["sight"], got
    assert got["jump"] == [True, False] and got["back"] == [True, False] and got["sent"] == [], got
    assert got["on"] is True and got["last"] == [False, False], got


def test_a_sentence_found_is_lit_and_only_his_click_chooses_it(p):  # noqa: F811
    got = p.js("""const real = window.__J_FAKE_DOOR, r = {};
      window.__J_FAKE_DOOR = async (route, b) => { const a = await real(route, b); if (route === "hello") a.routes = a.routes.concat(["line/choose", "card/make", "swap/queue"]); return route === "line/choose" ? { ok: true, state: "chosen" } : a; };
      await J.hello(); await J.buildSearch(); const [i] = await __run(1, 3);
      let id = -1, k = -1; for (let e = i; e < J.page.count() && id < 0; e++) { if (J.page.ep(e).watched || !J.page.ep(e).new) continue; await J.loadEp(e); for (const x of J.seq(e)) { const w = J.wordNow(x), ks = J.shownLines(x, w).ks; if (J.hasCard(w) || J.MARK.has(w[0])) continue; const n = ks.findIndex((q, j) => j > 0 && !J.pickOff(x, w, q)); if (n > 0) { id = x; k = ks[n]; break; } } }
      r.found = id >= 0; const text = J.wordNow(id)[9][k][0]; J.go(0, 0); await J.jumpTo(id, k); await __w(120);
      r.lit = [J.curWordId() === id, $("#stage .ln.sel .tx").textContent === text]; r.sent = %s;
      $("#stage .ln.sel .tx").click(); await __w(120); r.click = %s; window.__J_FAKE_DOOR = real; return r;""" % (SENT, SENT))
    assert got["found"] and got["lit"] == [True, True] and got["sent"] == [], got
    assert got["click"] == ["line/choose"], got


def test_the_way_back_is_the_word_whatever_was_done_to_the_list_since(p):  # noqa: F811
    got = p.js("""const [a] = await __run(1, 8), r = {}, far = J.page.count() - 1; for (let i = 0; i < J.page.count(); i++) await J.loadEp(i);
      const out = (() => { for (let i = J.page.count() - 1; i > a; i--) if (J.page.ep(i).new && J.seq(i).length) return J.seq(i)[0]; })();
      const chip = () => !$("#back").classList.contains("hide");
      J.go(a, 4); r.w = __at().word; await J.jumpTo(out); J.setOrder("freq"); __k("Backspace"); await __w(60); r.order = [__at().word, chip()];
      J.setOrder("meet"); J.go(a, J.seq(a).length); await J.jumpTo(out); __k("Backspace"); await __w(60); r.end = [J.S.ep === a, __at().end, chip()];
      // ⌫ after an episode turned, the filter pressed there: his word, as he had it
      J.go(a, 4); __k("PageDown"); await __w(30); J.setFilter(1); __k("Backspace"); await __w(60); r.plain = [J.S.ep === a, __at().word, J.S.filter, J.S.back == null];
      // left on an episode the filter shows none of, then the filter off elsewhere: that episode, never the word this page opened on
      const none = (() => { for (const f of [1, 2, 3]) { J.setFilter(f); for (let i = 0; i < J.page.count(); i++) if (i !== J.S.ep && J.page.ep(i).new > 2 && !J.seq(i).length) return i; } return -1; })();
      J.go(none, 0); await J.jumpTo(out); __k("Backspace"); await __w(60); r.none = [none >= 0, J.S.ep === none, J.S.wi]; J.setFilter(0);
      // walked back onto it by ↑ and ↓: the ↩ is gone; beside it, it stays
      J.go(a, 4); await J.jumpTo(J.seq(a)[2]); r.foot = [chip()]; __k("ArrowDown"); r.foot.push(chip()); __k("ArrowDown"); r.foot.push(chip());
      // another word at the same number (another order) isn't his place; a filter that shows the word jumped to stays on
      J.go(a, 4); await J.jumpTo(J.seq(a)[2]); J.setOrder("freq"); const other = J.seq(a).findIndex((id, k) => k === 4 && J.wordNow(id)[0] !== r.w); r.same = other < 0 ? "none" : (J.go(a, 4), chip()); J.setOrder("meet"); J.S.back = null;
      for (const f of [1, 2, 3]) { J.setFilter(f); const i = [...Array(J.page.count()).keys()].find((i) => i !== a && J.page.ep(i).new && J.seq(i).length); if (i == null) continue; J.go(a, 0); await J.jumpTo(J.seq(i)[0]); r.kept = [J.S.ep === i, J.S.filter === f]; break; }
      J.setFilter(0); await J.buildSearch(); const many = J.SLN.flatMap((c) => [...c.k]).some((k) => k > 0), was = J.SET.sentences; J.SET.sentences = 1; r.one = [many, J.findLines("の").concat(J.findLines("的")).every((x) => x.k === 0)]; J.SET.sentences = was; return r;""")
    assert got["same"] in (True, "none") and got["kept"] == [True, True] and got["one"] == [True, True], got
    assert got["order"] == [got["w"], False] and got["end"] == [True, True, False], got
    assert got["plain"] == [True, got["w"], 0, True] and got["none"] == [True, True, 0] and got["foot"] == [True, True, False], got


def test_the_way_back_survives_a_new_generate_and_a_word_gone_from_it(p):  # noqa: F811
    left = p.js("""const [a] = await __run(1, 8); J.go(a, 5); const at = __at(); const b = J.page.count() - 1; let x = -1; for (let i = b; i > a && x < 0; i--) if (J.page.ep(i).new) { await J.loadEp(i); x = J.seq(i)[0]; }
      await J.jumpTo(x); await __w(500); return at;""")
    p.write(_closed_up(p.parts, left["ep"], 2))
    p.open()
    back = """const c = !$("#back").classList.contains("hide"); $('#back [data-find="back"]').click(); await __w(120); return Object.assign(__at(), { chip: c, after: !$("#back").classList.contains("hide") });"""
    now = p.js(back)
    assert now["chip"] and not now["after"] and (now["ep"], now["word"], now["wi"]) == (left["ep"], left["word"], 3), (left, now)
    p.js("""J.go(%d, 5); let x = -1; for (let i = J.page.count() - 1; x < 0; i--) if (J.page.ep(i).new) { await J.loadEp(i); x = J.seq(i)[0]; } await J.jumpTo(x); await __w(500); return 1;""" % left["ep"])
    p.write(_closed_up(p.parts, left["ep"], 2, gone=5))         # (a list again another: the word at 5 no longer in it)
    p.open()
    now = p.js(back)
    assert now["chip"] and not now["after"] and now["ep"] == left["ep"] and now["end"] is False and now["word"], now


def test_the_old_reading_stands_beside_the_new_one_only_where_it_is_another_reading(p):  # noqa: F811
    # しんじる · しんずる is one verb said twice, in the way; あした · あす are two readings of 明日, and a dictionary has the second
    if p.lang != "ja":
        return
    got = p.js("""const i = [...Array(J.page.count()).keys()].find((i) => J.page.ep(i).new && !J.page.ep(i).watched), r = [];
      await J.loadEp(i); J.go(i, 0); const w = J.wordNow(J.curWordId());
      for (const x of [["信ずる", "信じる", "シンズル", "シンジル"], ["明日", "", "アス", "アシタ"]]) {
        w.splice(0, 4, ...x); J.drawWord(); await __w(30); const k = $("#stage .kana");
        r.push([[...k.querySelectorAll(".mo")].map((m) => m.textContent).join(""), (k.querySelector(".alt") || {}).textContent || ""]); }
      return r;""")
    assert got == [["しんじる", ""], ["あした", "· あす"]], got
