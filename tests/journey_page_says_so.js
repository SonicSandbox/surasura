/* SAYS-SO: the journey's toast Undo always answers, and a line's ! has one head that is true. Run by
   test_journey_says_so.py: window.__says() on the fixture's page, its door standing in. */
window.__says = async function () {
  "use strict";
  const J = window.__J, out = { miss: [], n: 0 };
  const ok = (what, good, got) => { out.n++; if (!good) out.miss.push(what + ": " + JSON.stringify(got)); };
  const $ = (s) => document.querySelector(s);
  const wait = async (n = 6) => { for (let k = 0; k < n; k++) await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0))); };
  const CALLS = []; let rec = [], cho = [], slow = null;
  const made = (b) => { const moved = rec.length > 0; rec = [{ id: 1, word: b.word, line: b.line_id, state: "pending", why: "Card asked: Connect makes it within 2 minutes." }]; return { ok: true, asked: true, queued: true, already: false, moved, after: false }; };
  window.__J_FAKE_DOOR = async (route, b) => {
    CALLS.push([route, b]);
    if (route === "hello") return { ok: true, v: 1, library: null, routes: ["words/mark", "words/undo", "settings/set", "swap/queue", "card/make", "line/choose", "episode/seen"] };
    if (route === "state") return { ok: true, at: Date.now(), swaps: rec, chosen: cho };
    if (route === "line/choose") { if (slow) await slow; if (rec.length) { rec = [Object.assign({}, rec[0], { line: b.line_id })]; return { ok: true, chosen: true, moved: true, after: false }; } cho = [{ word: b.word, line: b.line_id }]; return { ok: true, chosen: true, moved: false, after: false }; }
    if (b.undo) { rec = []; return { ok: true, undone: true }; }
    if (route === "card/make" || route === "swap/queue") return made(b);
    return { ok: true, at: Date.now(), marks: {} };
  };
  let f = null, c = null;                              // a word with no card, and one with its card, three sentences each
  for (let i = 0; i < J.page.count() && !(f && c); i++) {
    if (J.page.ep(i).watched) continue;
    await J.loadEp(i);
    (J.seq(i) || []).forEach((id, wi) => {
      const w = J.wordNow(id), ks = J.shownLines(id, w).ks;
      if (ks.length < 3 || ks.some((k) => J.lineItem(J.srcOf(id, w[9][k][1])) == null)) return;
      if (!f && !(w[6] & 8)) f = { i, wi, id }; if (!c && w[6] & 8 && w[10] === ks[0]) c = { i, wi, id };
    });
  }
  ok("a word with no card and one with its card were found", f && c, [f, c]);
  if (!f || !c) return out;
  const lid = (t, p) => { const w = J.wordNow(t.id), ln = w[9][J.shownLines(t.id, w).ks[p]]; return J.lineId(ln, J.srcOf(t.id, ln[1])); };
  const open = async (t) => { rec = []; cho = []; slow = null; J.ASKS.clear(); J.CHOSEN.clear(); J.go(t.i, t.wi); await J.hello(); await wait(); };
  const click = async (p) => { $(`#stage .ln[data-li="${p}"] .tx`).click(); await wait(); };
  const ask = async (p) => { await click(p); cho = []; $('#stage [data-act="pick"]').click(); await wait(); };
  const undo = async () => { const el = $("#toast button"), n = CALLS.length; el.click(); await wait(); return CALLS.slice(n).filter(([r, b]) => b && b.undo).length; };
  const said = () => ($("#toast").classList.contains("hide") ? "" : $("#toast span").textContent);

  for (const [t, name] of [[f, "Add now"], [c, "⇄"]]) {
    const word = J.wordNow(t.id)[0];
    await open(t); await ask(1);
    ok(`${name}: asked, with an Undo`, rec.length === 1 && !!$("#toast button"), [rec, said()]);
    rec = [Object.assign({}, rec[0], { state: "made", why: "" })]; await J.readSwaps(); await wait();
    let n = await undo();
    ok(`${name}: Undo once its card is made says so`, n === 0 && said() === `${word}: its card is made already, too late to undo. ${t === c ? "Press ⇄ on another sentence to change it." : "Don't want it? Delete it in Anki."}`, [n, said()]);
    await open(t); await ask(1); rec = []; await J.readSwaps(); await wait(); n = await undo();
    ok(`${name}: Undo of an ask gone meanwhile says so`, n === 0 && said() === `${word}: that ask has changed since, nothing to undo.`, [n, said()]);
  }
  // a sentence clicked since, its answer still out: the Undo waits for it, then takes the ask back where it is
  await open(f); await ask(1);
  let go; slow = new Promise((r) => { go = r; });
  $('#stage .ln[data-li="0"] .tx').click(); await wait(2);
  $("#toast button").click(); await wait(2); go(); await wait(10);
  ok("Undo while a press is on its way: taken back, and said", !rec.length && /no card asked/.test(said()), [rec, said()]);
  // the ask moved by a second press, then gone: its Undo (back to the line before) isn't silent either
  await open(f); await ask(1); await ask(2);
  rec = []; await J.readSwaps(); await wait(); await undo();
  ok("Undo of a moved ask gone meanwhile says so", /that ask has changed since/.test(said()), said());

  const tag = () => { const el = $('#stage .ln[data-li="1"] .lm .ak'); return el && [el.getAttribute("aria-label"), el.dataset.tip]; };
  const waits = async (t, why) => { await open(t); rec = [{ id: 1, word: J.wordNow(t.id)[0], line: lid(t, 1), state: "waits", why }]; await J.readSwaps(); J.go(t.i, t.wi); await wait(); return tag(); };
  const own = "Anki Miner found a card for it already.", no = "Anki refused its card.";
  for (const t of [f, c]) { const got = await waits(t, own); ok("a reason that names its card stands alone", got && got[0] === own && got[1] === own, got); }
  let got = await waits(f, "No card yet: anki refused its card.");
  ok("no card: No card yet, and why", got && got[0] === "No card yet" && got[1] === "No card yet\n" + no, got);
  for (const why of ["No new card yet: anki refused its card.", "No card yet: anki refused its card."]) {
    got = await waits(c, why);
    ok("a word with its card never says No card yet", got && got[0] === "No new card yet" && got[1] === "No new card yet\n" + no, got);
  }
  await open(f); rec = [{ id: 1, word: J.wordNow(f.id)[0], line: "999999:1", state: "waits", why: own }]; await J.readSwaps(); J.go(f.i, f.wi); await wait();
  const away = ($("#stage [data-away]") || { textContent: "" }).textContent;
  ok("…nor does the line under the sentences", away.startsWith("Anki Miner found a card for it already · "), away);
  return out;
};
