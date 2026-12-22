/* J-VIEW: *N new* is what is left (UX-FLOW row 2). Run by test_journey_page.py: window.__left(words), `words` each
   episode's words as the fixture made them, so every figure on the page is held against a count of its own. The places:
   the rail's head, ‹ ›'s hover, the picker's episode and its show, Up next, and the end card's own line. */
window.__left = async function (words) {
  "use strict";
  const J = window.__J, page = J.page, miss = [];
  let n = 0;
  const $ = (s) => document.querySelector(s);
  const wait = async () => { for (let k = 0; k < 2; k++) await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0))); };
  const left = (i) => words[i].filter((w) => !J.MARK.has(w)).length;
  const num = (t) => { const m = /(\d+) new/.exec(t || ""); return m ? Number(m[1]) : /nothing new/.test(t || "") ? 0 : null; };
  const is = (what, got, want) => { n++; if (got !== want) miss.push(`${what} says ${got}, ${want} are left`); };
  const head = () => num($("#rail .rs-head .nn").textContent);
  const until = async (f) => { for (let k = 0; k < 200 && !f(); k++) await new Promise((r) => setTimeout(r, 25)); };
  async function row(i) {                               // its row in the open picker, scrolled to
    const P = J.rail()._p;
    P.scroll.scrollTop = Math.max(0, P.list.indexOf("e" + i) * 32 - 100); await wait();
    return P.rows.get("e" + i);
  }
  const ofShow = (s) => { let t = 0; for (let i = 0; i < page.count(); i++) { const e = page.ep(i); if (e.show === s && !e.watched) t += left(i); } return t; };
  const showSays = (s) => { const el = J.rail()._p.rows.get("s" + s); return el ? num(el.querySelector(".r").textContent) : null; };

  /* an episode never opened on this page, marked elsewhere: opened, its head counts it as its words are read; the
     picker counts one still unread the same */
  let O = -1;
  for (let i = page.count() - 1; i >= 0 && O < 0; i--) { const e = page.ep(i); if (!e.watched && e.new >= 4 && !J.epReady(i)) O = i; }
  const back = J.S.ep;
  for (const list of [false, true]) {
    if (J.S.list !== list) J.toggleList();
    J.CHUNKS.clear(); J.WORDS.length = 0; J.SIDX.length = 0;      // as a page just opened
    for (const w of words[O].slice(0, 2)) J.MARK.set(w, "known");
    J.go(O, 0); await until(() => J.epReady(O)); await wait(); await wait();
    is(`an unread episode opened${list ? " in List" : ""}: the head`, head(), left(O));
    J.MARK.clear(); J.go(back, 0); await J.loadEp(back); await wait(); J.redrawMarks();
  }
  J.toggleList(); J.CHUNKS.clear(); J.WORDS.length = 0; J.SIDX.length = 0; await J.loadEp(back); J.go(back, 0); await wait();
  let U = -1;
  for (let i = page.count() - 1; i >= 0 && U < 0; i--) { const e = page.ep(i); if (!e.watched && e.new >= 4 && !J.epReady(i)) U = i; }
  if (U < 0) miss.push("no unread episode to try");
  else {
    for (const w of words[U].slice(0, 2)) J.MARK.set(w, "known");
    J.redrawMarks();
    const rail = J.rail(), s = page.ep(U).show;
    rail._p.shows.add(s); rail.picker();
    const el = await row(U);
    await until(() => num(el.querySelector(".r").textContent) === left(U)); await wait();
    is("the picker, an unread episode", num(el.querySelector(".r").textContent), left(U));
    const k = rail._p.list.indexOf("s" + s);
    if (k >= 0) { rail._p.scroll.scrollTop = Math.max(0, k * 32 - 100); await wait(); is("the picker, its show", showSays(s), ofShow(s)); }
    rail.close(); J.MARK.clear(); J.redrawMarks();
  }

  /* E: read, its neighbour before it (whose Up next and › name it) */
  let E = -1;
  for (let i = 1; i < page.count() && E < 0; i++) {
    const e = page.ep(i), b = page.ep(i - 1);
    if (!e.watched && !b.watched && e.show === b.show && e.new >= 6 && b.new >= 1) E = i;
  }
  const show = page.ep(E).show;
  await J.loadEp(E); J.go(E, 0); await wait();
  async function every(when) {
    is(`${when}: the head`, head(), left(E));
    const rail = J.rail(); rail._p.shows.add(show); rail.picker(); await J.buildSearch(); await wait();
    is(`${when}: the picker`, num((await row(E)).querySelector(".r").textContent), left(E));
    rail._p.scroll.scrollTop = Math.max(0, rail._p.list.indexOf("s" + show) * 32 - 100); await wait();
    is(`${when}: the picker's show`, showSays(show), ofShow(show));
    rail.close();
    await J.loadEp(E - 1); J.go(E - 1, 0); await wait();
    is(`${when}: ›'s hover`, num($('#rail [data-rs="next"]').dataset.tip), left(E));
    J.go(E - 1, J.seq(E - 1).length); await wait();
    is(`${when}: Up next`, num($("#stage .end .upn").textContent), left(E));
    await J.loadEp(E); J.go(E, J.seq(E).length); await wait();
    is(`${when}: the end card`, Number((/(\d+) still to learn/.exec($("#stage .end").textContent) || [])[1]), left(E));
    J.go(E, 0); await wait();
  }
  await every("nothing marked");
  const ids = [], seen = new Set();                     // three different words (the fixture repeats its words)
  for (const id of J.seq(E)) { const w = J.wordNow(id)[0]; if (!seen.has(w) && ids.length < 3) { seen.add(w); ids.push(id); } }
  for (const [k, id] of ids.entries()) {
    J.go(E, 0); J.markWord(k === 1 ? "ignore" : "known", id);
    is(`mark ${k + 1}, in the same turn: the head`, head(), left(E));
  }
  await every("three marked");
  J.CHUNKS.clear(); J.rail().update("all");             // only a few chunks stay decoded (`trimChunks`)
  is("its chunk let go: the head", head(), left(E));
  await J.loadEp(E); J.go(E, 0); await wait();
  J.markWord("known", ids[0]);                          // the same press again: cleared
  is("a mark cleared: the head", head(), left(E));
  await every("one cleared");
  J.rail().picker(); await row(E);                      // Undo in the toast, the picker open over the page
  J.markWord("known", ids[0]);
  is("marked under the open picker: its row", num(J.rail()._p.rows.get("e" + E).querySelector(".r").textContent), left(E));
  J.rail().close();
  J.MARK.clear(); J.redrawMarks();                      // Undo of a mark in the next episode, back on this one's end card
  J.go(E, 0); J.markWord("known", ids[0]);
  await J.loadEp(E - 1); J.go(E - 1, J.seq(E - 1).length); await wait();
  is("Up next, a word of it marked", num($("#stage .end .upn").textContent), left(E));
  J.MARK.delete(J.wordNow(ids[0])[0]); J.drawActs(J.wordNow(ids[0])[0]);     // (as `undoMark` draws it)
  is("Up next, that mark undone", num($("#stage .end .upn").textContent), left(E));
  J.go(E, 0); await wait();
  {                                                     // Ready to watch says the same episode's words in the same picker
    const R = [E, words[E].length + 2];                 // (two of its words are an earlier episode's: `_new_words` counts them)
    page.head.ready_list = [R];
    {
      J.MARK.set(words[R[0]][0], "known"); J.redrawMarks();
      const rail = J.rail(), say = () => /(\d+) to learn/.exec(rail._p.rows.get("r0").textContent);
      const gone = words[R[0]].filter((w) => J.MARK.has(w)).length;
      rail.picker(); await J.buildSearch(); rail._p.scroll.scrollTop = 0; await wait();
      is("Ready to watch, one of its words marked", Number((say() || [])[1]), R[1] - gone);
      J.MARK.clear(); J.redrawMarks();
      is("Ready to watch, the marks read back empty under the open picker", Number((say() || [])[1]), R[1]);
      rail.close();
    }
  }
  J.setFilter(1); await J.loadEp(E); await wait();
  J.go(E, (J.seq(E) || []).length); await wait();
  const f = /(\d+) still to learn/.exec($("#stage .end").textContent);
  if (f) is("a filter on: the end card", Number(f[1]), left(E));
  is("a filter on: the head", head(), left(E));
  J.setFilter(0); await J.loadEp(E); J.go(E, 0);
  J.MARK.clear(); J.redrawMarks();
  is("the marks read back empty: the head", head(), left(E));
  await every("the marks read back empty");
  return { miss, n };
};
