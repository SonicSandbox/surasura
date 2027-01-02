/* ASK-WHY 2: a sentence another card has. Run by test_own_pick.py: window.__held() on the fixture's page, its door standing
   in (`lines/held` answers from `cards`: the word of each card and its sentence as the card keeps it). */
window.__held = async function () {
  "use strict";
  const J = window.__J, out = { miss: [], n: 0, notes: {} };
  const ok = (what, good, got) => { out.n++; if (!good) out.miss.push(what + (got === undefined ? "" : ": " + (typeof got === "string" ? got : JSON.stringify(got)))); };
  const $ = (s) => document.querySelector(s), $$ = (s) => [...document.querySelectorAll(s)];
  const wait = async (n = 5) => { for (let k = 0; k < n; k++) await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0))); };
  const CALLS = [];
  let cards = [], stamp = "a", rec = [], cho = [];
  window.__J_FAKE_DOOR = async (route, b) => {
    CALLS.push([route, b]);
    if (route === "hello") return { ok: true, v: 1, library: null, routes: ["words/mark", "words/undo", "line/flag", "settings/set", "swap/queue", "card/make", "line/choose", "clip/cut", "word/audio", "episode/seen", "lines/held"] };
    if (route === "state") return { ok: true, at: Date.now(), swaps: rec, chosen: cho };
    if (route === "lines/held") return b.have === stamp ? { ok: true, stamp } : { ok: true, stamp, lines: cards };
    if (route === "line/choose") { cho = [{ word: b.word, line: b.line_id }]; return { ok: true, chosen: true, moved: false, after: false }; }
    if (route === "card/make" || route === "swap/queue") { rec = [{ id: 1, word: b.word, line: b.line_id, state: "pending", why: "Card asked: Connect makes it within 2 minutes." }]; cho = []; return { ok: true, asked: true, queued: true, already: false, moved: false, after: false }; }
    return { ok: true, at: Date.now(), marks: {} };
  };
  // a word with no card and three sentences, and one with its card on its first
  let f = null, c = null;
  for (let i = 0; i < J.page.count() && !(f && c); i++) {
    if (J.page.ep(i).watched) continue;
    await J.loadEp(i);
    (J.seq(i) || []).forEach((id, wi) => {
      const w = J.wordNow(id), ks = J.shownLines(id, w).ks, texts = new Set(ks.map((k) => w[9][k][0]));
      if (texts.size < 3 || ks.some((k) => J.lineItem(J.srcOf(id, w[9][k][1])) == null)) return;
      if (!f && !(w[6] & 8)) f = { i, wi, id }; if (!c && w[6] & 8 && w[10] === ks[0]) c = { i, wi, id };
    });
  }
  ok("a word with no card and one with, three sentences each, were found", f && c);
  if (!f || !c) return out;
  const line = (id, p) => { const w = J.wordNow(id); return w[9][J.shownLines(id, w).ks[p]]; };
  const lid = (id, p) => J.lineId(line(id, p), J.srcOf(id, line(id, p)[1]));
  const mark = (p) => { const el = $(`#stage .ln[data-li="${p}"] .lm .li`); return !el ? "-" : el.classList.contains("held") ? "held" : el.classList.contains("waits") ? "!" : el.classList.contains("ask") ? "lit" : el.classList.contains("pick") ? "☆" : "★"; };
  const marks = () => [0, 1, 2].map(mark).join(" ");
  const tip = (p) => ($(`#stage .ln[data-li="${p}"] .lm .li`) || { dataset: {} }).dataset.tip || "";
  const sent = (n) => CALLS.slice(n).filter(([r]) => ["line/choose", "swap/queue", "card/make"].includes(r)).map(([r, b]) => [r, b.line_id]);
  // the page as opened anew on a word: nothing chosen or asked in it, Surasura asked what cards hold
  let at = 0;
  const open = async (t, held) => { cards = held; stamp = "s" + ++at; rec = []; cho = []; J.ASKS.clear(); J.CHOSEN.clear(); J.go(t.i, t.wi); await J.hello(); await wait(); };
  const other = "触る", id = f.id, w = J.wordNow(id);

  await open(f, []);
  ok("no card has one: ☆ on the first sentence, no other mark", marks() === "☆ - -", marks());
  const asCard = (t) => "<b>" + t.slice(0, 1) + "</b>" + t.slice(1).replace(/[。、？！]/g, "") + "<br>";     // as Anki keeps it
  const norm = (t) => (J.normLine ? J.normLine(t) : t);

  await open(f, [[norm(asCard(line(id, 0)[0])), other]]);
  out.notes.one = [marks(), tip(0)];
  ok("another card has the first: ☆ on the next, the first says whose", marks() === "held ☆ -" && tip(0).includes(other), out.notes.one);
  ok("…and the next is the one lit for ⇄ / Add now", J.S.line === 1 && $("#stage .ln.sel").dataset.li === "1", J.S.line);
  let n = CALLS.length; $('#stage [data-act="pick"]').click(); await wait();
  ok("Add now with no sentence chosen asks for the free one", JSON.stringify(sent(n)) === JSON.stringify([["card/make", lid(id, 1)]]), sent(n));

  await open(f, [[norm(line(id, 0)[0]), other]]);
  n = CALLS.length; $('#stage .ln[data-li="0"] .tx').click(); await wait();
  ok("a sentence clicked stays that one, though another card has it", J.S.line === 0 && JSON.stringify(sent(n)) === JSON.stringify([["line/choose", lid(id, 0)]]), sent(n));
  ok("…its icon still says whose it is, no ☆ promises it", mark(0) === "held" && tip(0).includes(other) && mark(1) === "-", [marks(), tip(0)]);
  n = CALLS.length; $('#stage [data-act="pick"]').click(); await wait();
  ok("…and Add now sends that very sentence, never another in silence", JSON.stringify(sent(n)) === JSON.stringify([["card/make", lid(id, 0)]]), sent(n));
  const said = () => ($("#toast span") || {}).textContent || "";
  ok("…says at once whose card has it, never that its card is made from it", said().includes("this sentence is on another card") && said().includes(other) && !/makes its card/.test(said()), said());
  ok("…and so does its mark: the !, before Connect has looked", mark(0) === "!" && tip(0).includes(other) && J.S.line === 0, [mark(0), tip(0)]);
  rec = [Object.assign({}, rec[0], { state: "waits", why: "No card yet: another card already has the sentence you picked." })]; await J.readSwaps(); await wait();
  ok("…asked and refused: the !, and whose card has it", mark(0) === "!" && tip(0).startsWith("No card yet") && tip(0).includes(other), tip(0));

  await open(f, [0, 1, 2].map((p) => [norm(line(id, p)[0]), other]));
  out.notes.all = [marks(), tip(0), ($('#stage [data-act="pick"]') || { dataset: {} }).dataset.tip];
  ok("every sentence taken: no ☆ at all, each says whose", marks() === "held held held" && [0, 1, 2].every((p) => tip(p).includes(other)), out.notes.all);
  ok("…said on the icon before a card is asked", tip(0) !== out.notes.one[1] && tip(0).includes("Every sentence here"), tip(0));
  ok("…and Add now is dim, its hover says why", $('#stage [data-act="pick"]').classList.contains("dim") && out.notes.all[2].includes("Every sentence here"), out.notes.all[2]);
  $('#stage [data-act="pick"]').click(); await wait();
  ok("…and a press says it too", said().includes("every sentence here"), said());

  await open(f, [[norm(line(id, 0)[0]), w[0]]]);
  ok("the word's own card is no other's", marks() === "☆ - -", marks());
  await open(f, [[norm(line(id, 0)[0]), w[0]], [norm(line(id, 0)[0]), other]]);
  ok("…but one line two cards hold is another's too", mark(0) === "held" && tip(0).includes(other), [marks(), tip(0)]);

  await open(c, [[norm(line(c.id, 1)[0]), other]]);
  ok("a word with its card: ★ on its own, the one another card has marked, no ☆", marks() === "★ held -" && J.S.line === 0, marks());
  { const el = $('#stage .ln[data-li="1"] .tx'); el.click(); n = CALLS.length; $('#stage [data-act="pick"]').click(); await wait(); }
  ok("…⇄ on that one: sent as pressed, and says whose it is", JSON.stringify(sent(n)) === JSON.stringify([["swap/queue", lid(c.id, 1)]]) && said().includes(other) && mark(1) === "!", [sent(n), said(), mark(1)]);
  await open(c, []); $('#stage .ln[data-li="1"] .tx').click(); $('#stage [data-act="pick"]').click(); await wait();
  ok("…⇄ on a free one says what it did before", /queued, Swap makes its new card/.test(said()) && mark(1) === "lit", [said(), mark(1)]);

  // UNDO-AGAIN: a ⇄ taken back since the list was made: the list's ★ is on the sentence the card left, the record knows
  // the one it holds. Before: ★ and the dim ⇄ on the one left, and ⇄ on the other refused as the card's own
  const cw = J.wordNow(c.id)[0], dim = (p) => { $(`#stage .ln[data-li="${p}"] .tx`).click(); return $('#stage [data-act="pick"]').classList.contains("dim"); };
  const mine = (...ps) => ps.map((p) => [norm(asCard(line(c.id, p)[0])), cw]);
  await open(c, mine(1));
  ok("the record says another of its sentences is on its card: ★ goes there", marks() === "- ★ -", marks());
  ok("…⇄ is dim on that one, free on the one it left", dim(1) && !dim(0), [dim(1), dim(0)]);
  await open(c, mine(0));
  ok("the record says the list's own: ★ stays", marks() === "★ - -" && dim(0) && !dim(1), marks());
  await open(c, mine(1, 0));
  ok("two cards of the word, one on the list's: ★ stays", marks() === "★ - -", marks());

  // a card asked on this page for another word, from the very same sentence: this word's pick leaves it alone at once
  await open(f, []);
  rec = [{ id: 9, word: other, line: lid(id, 0), state: "pending", why: "Card asked." }]; await J.readSwaps(); J.go(f.i, f.wi); await wait();
  ok("a card asked from it for another word holds it too", marks() === "held ☆ -" && tip(0).includes(other), [marks(), tip(0)]);
  rec = [{ id: 9, word: other, line: lid(id, 0), state: "waits", why: "No card yet: x." }]; await J.readSwaps(); J.go(f.i, f.wi); await wait();
  ok("…not one that gave none", marks() === "☆ - -", marks());

  // ⇄ on a sentence another card has: the ! stays while Connect looks at it, never *Making its card*; a free one spins
  const look = () => ["running", "waits"].filter((c) => $(`#stage .lines .ak.${c}`)).join("+");
  await open(f, [[norm(line(id, 0)[0]), other]]);
  rec = [{ id: 10, word: J.wordNow(id)[0], line: lid(id, 0), state: "running", why: "Connect is making its card now." }]; await J.readSwaps(); J.go(f.i, f.wi); await wait();
  ok("a sentence another card has: no *Making its card* while Connect looks", look() === "waits", look());
  rec = [{ id: 10, word: J.wordNow(id)[0], line: lid(id, 1), state: "running", why: "Connect is making its card now." }]; await J.readSwaps(); J.go(f.i, f.wi); await wait();
  ok("…a free sentence says its card is being made", look() === "running", look());
  rec = [];

  // what it costs: Surasura says it once; asked again it says *the same*, and the page draws nothing again
  await open(f, [[norm(line(id, 0)[0]), other]]);
  n = CALLS.length; const before = $("#stage .lines"); await J.hello(); await wait();
  const again = CALLS.slice(n).filter(([r]) => r === "lines/held");
  ok("asked again with what it has: one short question, nothing drawn again", again.length === 1 && again[0][1].have === stamp && $("#stage .lines") === before, again.map((x) => x[1]));

  // two questions out at once: the older answer, come last, never takes the newer one's place
  await open(f, []);
  { const door = window.__J_FAKE_DOOR, late = []; let k = 0;
    window.__J_FAKE_DOOR = (r, b) => r !== "lines/held" ? door(r, b) : new Promise((go) => { const me = k++; late.push(() => go({ ok: true, stamp: "q" + me, lines: me ? [[norm(line(id, 0)[0]), other]] : [] })); });
    const both = [J.readHeld(), J.readHeld()]; late[1](); await wait(); late[0](); await Promise.all(both); await wait();
    window.__J_FAKE_DOOR = door; }
  ok("an older answer come late is left", marks() === "held ☆ -", marks());

  // List: each card its own
  await open(f, [[norm(line(id, 0)[0]), other]]);
  J.toggleList(); await wait();
  const lc = [...document.querySelectorAll(`.lc[data-k="${f.wi}"] .ln`)].map((el) => { const m = el.querySelector(".lm .li"); return !m ? "-" : m.classList.contains("held") ? "held" : m.classList.contains("pick") ? "☆" : "?"; }).slice(0, 3).join(" ");
  ok("List says the same", lc === "held ☆ -", lc);
  J.toggleList(); await wait();
  return out;
};
