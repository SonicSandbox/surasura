/* J-VIEW: a press keeps its own place on screen. Run by test_journey_page.py at each width and scale (window.__anchor()):
   every fold, tab and choice pressed with its box scrolled to the middle and to its very end, the pressed part's top
   read before and after, measured in its box (below 1100 px the meaning's box itself grows up from the window's foot).
   Returns the misses, and how many presses were measured with their box scrolled. */
window.__anchor = async function () {
  "use strict";
  const J = window.__J, S = J.S, miss = [];
  let n = 0, ends = 0;
  const $ = (s) => document.querySelector(s);
  const frame = () => new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)));
  const settle = async () => { await frame(); await frame(); };
  const at = (sel, box) => { const e = $(sel); return e ? e.getBoundingClientRect().top - box.getBoundingClientRect().top : null; };
  async function press(name, sel, boxSel, where) {
    const el = $(sel), box = $(boxSel);
    if (!el) { miss.push(`${name}: ${sel} isn't there`); return; }
    if (where === "end") box.scrollTop = 1e9; else box.scrollTop += el.getBoundingClientRect().top - box.getBoundingClientRect().top - box.clientHeight / 2;
    await settle();
    if (box.scrollTop > 0) { n++; if (where === "end") ends++; }
    const a = at(sel, box);
    el.click(); await settle();
    const b = at(sel, box);
    if (b == null || Math.abs(b - a) > 1) miss.push(`${name} (${where}): ${a.toFixed(1)} -> ${b == null ? "gone" : b.toFixed(1)}`);
  }
  await J.blob("meanings"); await J.blob("kanji");
  let E = -1;
  for (let i = 0; i < J.page.count() && E < 0; i++) { const e = J.page.ep(i); if (!e.watched && e.new >= 8) E = i; }
  J.go(E, 2); await J.loadEp(E);
  for (const id of J.seq(E)) { const w = J.wordNow(id); while (w[9].length < 3) w[9].push(w[9][0].slice()); }   // three lines each, so a second one is there to choose
  const forms = J.wordNow(J.seq(E)[2]);                  // a word met in many forms, so More has a fold worth folding
  forms[4] = Array.from({ length: 60 }, (_, k) => forms[0] + "·" + k);
  if (S.list) J.toggleList();
  J.drawWord(); S.open.meaning = false; S.open.forms = false; J.drawDesk(); await settle();
  for (const where of ["middle", "end"]) {
    for (const [name, sel] of [["Meaning shown", "#b-meaning"], ["Forms opened", '[data-open="forms"]'], ["Smaller meanings", "#b-mszdn"], ["Bigger meanings", "#b-mszup"],
      ["Forms closed", '[data-open="forms"]'], ["Forms opened again", '[data-open="forms"]'], ["Meaning hidden", "#b-meaning"], ["Forms closed, no meaning", '[data-open="forms"]']]) await press(name, sel, "#desk", where);
    await press("a line chosen", '.ln[data-li="1"]', "#stage", where);
    await press("Add now / Swap", '[data-act="pick"]', "#stage", where);
  }
  // the empty room a hold leaves goes as he scrolls up, and with the next word
  const desk = $("#desk"), room = () => { const r = desk.querySelector(".room"); return r ? r.offsetHeight : 0; };
  S.open.forms = true; J.drawDesk(); desk.scrollTop = 1e9; await settle();
  if (desk.scrollTop > 40) {
    $('[data-open="forms"]').click(); await settle();
    const left = room();
    desk.scrollTop = 0; await settle();
    if (room() !== 0) miss.push(`the room stays after scrolling back up: ${left} -> ${room()}`);
    S.open.forms = true; J.drawDesk(); desk.scrollTop = 1e9; await settle(); $('[data-open="forms"]').click(); await settle();
    J.step(1); await settle();
    if (room() !== 0) miss.push(`the room stays on the next word: ${room()}`);
    J.step(-1); await settle();
  }
  // folded at the very end, then opened again: the room goes, nothing blank under what came back
  S.open.forms = true; J.drawDesk(); desk.scrollTop = 1e9; await settle();
  if (desk.scrollTop > 40) {
    $('[data-open="forms"]').click(); await settle(); $('[data-open="forms"]').click(); await settle();
    if (room() > 1) miss.push(`the room stays once the fold is open again: ${room()}`);
  }
  // Focus and List: the word he is on stays the word he sees
  const stage = $("#stage");
  J.toggleFocus(true); await settle();
  await press("Focus: a line chosen", '.ln[data-li="0"]', "#stage", "middle");
  J.toggleFocus(false); await settle();
  J.go(E, 4); await settle();
  J.toggleList(); await settle(); await settle();
  const sTop = stage.getBoundingClientRect().top, card = $('.lc[data-k="4"]').getBoundingClientRect();
  if (S.wi !== 4 || card.top < sTop - 1 || card.top > sTop + stage.clientHeight / 2) miss.push(`List opened away from its word: word ${S.wi}, its card at ${(card.top - sTop).toFixed(0)}`);
  for (const where of ["middle"]) for (const [name, sel] of [["List: a line chosen", '.lc[data-k="4"] .ln[data-li="1"]'], ["List: Add now / Swap", '.lc[data-k="4"] [data-act="pick"]'], ["List: Known", '.lc[data-k="4"] [data-act="known"]'], ["List: Known off", '.lc[data-k="4"] [data-act="known"]']]) await press(name, sel, "#stage", where);
  // a word pressed on the left, or found by search, is the card he sees and the word the keys act on — the last one too
  for (const [how, k] of [["the rail", 6], ["the rail", J.seq(E).length - 1], ["the rail", 0], ["search", 5]]) {
    if (how === "search") await J.jumpTo(J.seq(E)[k]); else J.page.go(E, k);
    await settle(); await settle();
    const r = $(`.lc[data-k="${k}"]`).getBoundingClientRect(), s = stage.getBoundingClientRect();
    if (J.S.wi !== k || r.top < s.top - 1 || r.top > s.bottom - 40) miss.push(`List, ${how} to word ${k}: the word is ${J.S.wi}, its card ${(r.top - s.top).toFixed(0)} px down`);
  }
  // an order or a filter picked in List: the word the keys act on is the one on screen
  const seen = (what) => {
    const r = $(`.lc[data-k="${S.wi}"]`).getBoundingClientRect(), s = stage.getBoundingClientRect();
    if (r.top < s.top - 1 || r.top > s.bottom - 40) miss.push(`List, ${what}: the word is ${S.wi}, its card ${(r.top - s.top).toFixed(0)} px down`);
  };
  J.page.go(E, 6); await settle();
  J.setOrder(S.order === "freq" ? "meet" : "freq"); await settle(); await settle(); seen("the order changed");
  J.setOrder(S.order === "freq" ? "meet" : "freq"); await settle(); await settle();
  J.page.go(E, 6); await settle(); J.setFilter(1); await settle(); J.setFilter(0); await settle(); await settle(); seen("a filter on and off");
  // brought to the last word, its end card already on screen: not read to its end, so not pre-studied; one step on is
  if (innerHeight > 1000) {
    const on = () => !!(J.PRE.get(E) || {}).on, last = J.seq(E).length - 1, sec = () => new Promise((r) => setTimeout(r, J.D14_MS + 300));
    J.PRE.delete(E); J.page.go(E, 0); await settle(); J.page.go(E, last); await sec();
    const e = $("#stage .lend").getBoundingClientRect(), s = stage.getBoundingClientRect();
    if (Math.min(e.bottom, s.bottom) - e.top < e.height * .6) miss.push("the end card isn't on screen from the last word: nothing tried");
    if (on()) miss.push("a last word pressed on the left marked the episode pre-studied");
    stage.dispatchEvent(new WheelEvent("wheel", { deltaY: 100, bubbles: true })); await sec();
    if (!on()) miss.push("scrolling on at its end didn't mark it");
    J.PRE.delete(E); J.toggleList(); J.go(E, last); J.toggleList(); await sec();
    if (on()) miss.push("List opened on the last word marked the episode pre-studied");
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true })); await sec();
    if (!on()) miss.push("\u2193 to the end card in List didn't mark it");
    // a filter on and off within the second: its short list showed the end card, the whole one he is back on doesn't
    J.PRE.delete(E); J.page.go(E, 0); await settle(); J.setFilter(1); await settle(); J.setFilter(0); await sec();
    if (on()) miss.push("a filter on and off marked the episode pre-studied");
    // List left within the second: its end card is gone, and marks nothing
    J.PRE.delete(E); J.page.go(E, 0); await settle(); stage.scrollTop = 1e9; await settle(); J.toggleList(); J.go(E, 0); await sec();
    if (on()) miss.push("an end card left within its second marked the episode");
    J.toggleList(); await settle();
    // a list that fits the screen whole: nothing was brought, its end counts after its second as ever
    let X = -1;
    for (let i = 0; i < J.page.count() && X < 0; i++) {
      const e = J.page.ep(i); if (e.watched || e.new < 2 || e.new > 3) continue;
      await J.loadEp(i); for (const id of J.seq(i)) J.wordNow(id)[9].length = 1; J.go(i, 1); await settle(); if (stage.scrollHeight <= stage.clientHeight) X = i;
    }
    if (X < 0) miss.push("no episode fits the screen: nothing tried");
    else { J.PRE.delete(X); J.go(E, 0); await settle(); J.go(X, 1); await sec(); if (!(J.PRE.get(X) || {}).on) miss.push("a list that fits whole never marked its episode"); }
    J.PRE.delete(E); J.page.go(E, 0); await settle();
  }
  J.toggleList(); await settle();
  if (stage.scrollTop > 0) miss.push(`the word view opened scrolled down ${stage.scrollTop.toFixed(0)}`);
  // the picker: a show opened and folded in the middle and at the very end
  const rail = J.rail(); if (!rail.isOpen()) rail.picker(); await settle();
  const P = rail._p, shown = [...document.querySelectorAll(".pr.s")].sort((a, b) => a.offsetTop - b.offsetTop);
  await press("picker: a show pressed", `.pr.s[data-show="${shown[0].dataset.show}"]`, ".rs-scroll", "middle");
  P.scroll.scrollTop = 1e9; await settle();
  const last = [...document.querySelectorAll(".pr.s")].sort((a, b) => a.offsetTop - b.offsetTop).pop();
  if (last) {
    const sel = `.pr.s[data-show="${last.dataset.show}"]`;
    if (!P.shows.has(Number(last.dataset.show))) await press("picker: the last show opened", sel, ".rs-scroll", "middle");
    P.scroll.scrollTop = Math.min(1e9, $(sel).offsetTop - 60); await settle();
    const a = at(sel, P.scroll), max = P.scroll.scrollTop;
    $(sel).click(); await settle();
    const b = at(sel, P.scroll);
    if (b == null || Math.abs(b - a) > 1) miss.push(`picker: the last show folded at ${max.toFixed(0)}: ${a} -> ${b}`);
  }
  rail.close();
  return { miss, n, ends };
};
