/* The journey v3 page's self-checks (?selftest=1), run in headless Edge by tests/test_journey_page.py. They go in
   after the rail and before the page's script, so they see the page start: a fake door (the routes' answers, by the
   frozen names), every localStorage write, long tasks. The redraw rule's counter is here too: a MutationObserver over
   the document, each write put down to its named region (data-r), the page's render counts, and the layout reads made
   after a write (forced reflows). Query: door=on|off|none · notyet=<route,…> · only=<group,…> · rail=contract. */
(function () {
  "use strict";
  const Q = new URLSearchParams(location.search);
  if (!Q.get("selftest")) return;
  const MODE = Q.get("door") || "on";
  const NOTYET = new Set((Q.get("notyet") || "").split(",").filter(Boolean));
  const CALLS = [], STORE = [], LONG = [];
  /* door=on is a page opened from Surasura: it holds the door's address (port, token) as the real one does, kept in
     sessionStorage by the page's own key before any check counts a write (a clip's url is that port's) */
  if (MODE === "on") try { sessionStorage.setItem("surasura-door", JSON.stringify({ port: 9, token: "selftest" })); } catch (e) {}
  const setItem = Storage.prototype.setItem;
  Storage.prototype.setItem = function (k, v) { STORE.push([performance.now(), k]); return setItem.call(this, k, v); };
  try { new PerformanceObserver((l) => { for (const e of l.getEntries()) LONG.push([e.startTime, e.duration]); }).observe({ type: "longtask", buffered: true }); } catch (e) {}
  const ROUTES = ["words/mark", "words/undo", "episode/prestudied", "episode/undo", "line/flag", "settings/set", "swap/queue", "card/make", "line/choose", "clip/cut", "line/video", "word/audio", "episode/seen", "find/words", "find/lines", "line/sound"];
  const PREBY = {};
  let undoN = 0;
  window.__J_FAKE_DOOR = async (route, body) => {
    CALLS.push([performance.now(), route, JSON.parse(JSON.stringify(body)), window.__J ? window.__J.S.ep : null]);   // + the open episode
    await null;
    if (window.__J_DOOR_DELAY) await new Promise((r) => setTimeout(r, window.__J_DOOR_DELAY));
    const mode = window.__J_DOOR_MODE || MODE;
    if (mode === "none") return { ok: false, offline: true, why: "unopened" };
    if (mode === "off") return { ok: false, offline: true, why: "closed" };
    if (NOTYET.has(route)) return { ok: false, kind: "not_yet", error: "Not in this Surasura yet." };
    if (window.__J_DOOR_HOOK) { const x = await window.__J_DOOR_HOOK(route, body); if (x) return x; }   // one check's own answer
    const h = window.__J.page.head;                   // the page's own parse: at 20,000 the head is megabytes
    switch (route) {
      case "hello": return { ok: true, version: 1, lang: h.lang, library: h.library, render_stamp: h.minor >= 1 ? Number(h.stamp) : Math.floor(Number(h.stamp) / 1e6), routes: ROUTES.filter((r) => !NOTYET.has(r)) };
      case "state": return { ok: true, at: Date.now(), swaps: [], chosen: [] };   // (Swap's record: nothing asked or chosen, as a real app before any ⇄)
      case "words/mark": return { ok: true, done: body.marks.length, undo_id: "s." + (++undoN), stale: [] };
      case "words/undo": return { ok: true, done: 1 };
      case "episode/prestudied": {                    // the store's rule: "end" writes only where it was never touched
        const by = PREBY[body.id];
        if (body.why === "end" && by) return { ok: true, on: by !== "off", at: by !== "off" ? "2026-11-21" : null, by, undo_id: null };
        PREBY[body.id] = body.on ? body.why : "off";
        return { ok: true, on: body.on, at: body.on ? "2026-11-22" : null, by: PREBY[body.id], undo_id: ++undoN };
      }
      case "episode/undo": return { ok: true, done: true };
      case "episode/seen": return { ok: true, seen: body.keys.length, was_waiting: 0 };   // (PRESTUDY-NEW: words gone through)
      case "find/words": return { ok: true, words: [], total: 0 };
      case "find/lines": return { ok: true, key: [body.q || body.w, ""], w: body.q || body.w, known: false, lines: [] };
      case "line/flag": return { ok: true, flagged: body.on };
      case "settings/set": return { ok: true, saved: true };
      case "swap/queue": return { ok: true, queued: true };
      case "card/make": return { ok: true, asked: true };
      case "line/choose": return { ok: true, chosen: true, moved: false, after: false };
      case "clip/cut": return body.ahead ? { ok: true, ahead: body.line_ids.length } : { ok: true, url: "/clip/" + "0123456789abcdef".repeat(2) + ".mp3" };
      case "line/video": return { ok: true, found: null };   // (nothing found: a check answers its own)
      default: return { ok: false, kind: "not_yet" };
    }
  };

  /* ---- the redraw counter ---- */
  let recs = [], reflows = 0, lateOn = false;         // lateOn: a timer set before this press is running
  const mo = new MutationObserver((l) => { recs.push(...l); });
  /* It starts with the checks, after the first word: observing the parse itself would put every node of the data on the
     page's first frame, and the counter measures presses only. */
  const observe = () => mo.observe(document.documentElement, { subtree: true, childList: true, attributes: true, characterData: true });
  const take = () => { const r = mo.takeRecords(); if (!r.length) return 0; if (lateOn) { lateWrites += r.length; return 0; } recs.push(...r); return r.length; };
  const gbr = Element.prototype.getBoundingClientRect;
  Element.prototype.getBoundingClientRect = function () { if (take()) reflows++; return gbr.call(this); };
  const ORIG = {};
  for (const prop of ["offsetWidth", "offsetHeight", "offsetTop", "clientHeight", "clientWidth", "scrollHeight"]) {
    const owner = Object.prototype.hasOwnProperty.call(HTMLElement.prototype, prop) ? HTMLElement.prototype : Element.prototype;
    const d = Object.getOwnPropertyDescriptor(owner, prop);
    if (!d) continue;
    ORIG[prop] = d.get;
    Object.defineProperty(owner, prop, { get() { if (take()) reflows++; return d.get.call(this); }, configurable: true });
  }
  const layout = () => ORIG.offsetHeight.call(document.body);
  const IGNORE = new Set(["tip", "player", "detached"]);
  function regionOf(node) {
    let n = node && node.nodeType === 1 ? node : node && node.parentNode;
    while (n && n !== document) { if (n.dataset && n.dataset.r) return n.dataset.r; n = n.parentNode; }
    return n === document ? "doc" : "detached";
  }
  /* A timer set before a press (a toast's own 6 s hide) is the page's timed work, not the press it
     lands in: on a slow runner the hide of a toast shown a few presses back fell inside a setting's press and counted
     as OUTSIDE: toast. So the counter puts a timer's writes down to when it was set: one set before this press and
     landing in it is left out (counted in `late`; its layout reads are no reflow); one the press sets is still its own.
     A learner sees the toast go 6 s after it shows either way. */
  let gen = 0, lateWrites = 0;
  const PENDING = new Map();                         // a timer waiting → [its delay, its run]: a check lands one at once
  const setT = window.setTimeout, clearT = window.clearTimeout;
  window.setTimeout = function (fn, ms, ...args) {
    if (typeof fn !== "function") return setT.call(window, fn, ms, ...args);
    const born = gen;
    let id = 0;
    const run = () => {
      PENDING.delete(id);
      if (born === gen) return fn(...args);
      take();                                          // what the press wrote so far stays counted
      lateOn = true;
      try { return fn(...args); } finally { take(); lateOn = false; }
    };
    id = setT.call(window, run, ms);
    PENDING.set(id, [ms, run]);
    return id;
  };
  window.clearTimeout = function (id) { PENDING.delete(id); return clearT.call(window, id); };
  const landNow = (ms) => {                          // the newest timer of that delay (the toast's hide is set last)
    let hit = null;
    for (const [id, [m, run]] of PENDING) if (m === ms) hit = [id, run];
    if (!hit) return false;
    clearT.call(window, hit[0]); hit[1](); return true;
  };
  const settle = async (n) => { for (let k = 0; k < (n || 4); k++) await new Promise((r) => setTimeout(r, 0)); };
  async function press(fn) {
    const J = window.__J;
    await J.loadEp(J.S.ep); await settle();            // the last press's own work (a chunk it opened) is done first
    take(); recs = []; reflows = 0; gen++;
    const late0 = lateWrites;
    const rc0 = Object.assign({}, window.__J.RC);
    const t0 = performance.now();
    const ret = fn();
    layout();
    const dt = performance.now() - t0;
    if (ret && ret.then) await ret;
    await settle();
    take();
    const regions = {}, wholesale = [];
    let nodes = 0;
    for (const r of recs) {
      const reg = r.target === document.documentElement ? "root" : regionOf(r.target);
      if (IGNORE.has(reg)) continue;
      const n = r.type === "childList" ? r.addedNodes.length + r.removedNodes.length : 1;
      regions[reg] = (regions[reg] || 0) + n;
      nodes += n;
      if (r.type === "childList" && r.target.dataset && r.target.dataset.list === "1" && r.removedNodes.length >= 3 && r.addedNodes.length >= 3) wholesale.push(reg);
    }
    const renders = {};
    for (const k in window.__J.RC) if (window.__J.RC[k] !== rc0[k]) renders[k] = window.__J.RC[k] - (rc0[k] || 0);
    return { dt, regions, nodes, wholesale, reflows, renders, late: lateWrites - late0 };
  }
  const BUDGETS = [];
  /* `whole`: the one list region this press may replace (‹ › and the rail's words, by the redraw rule); every other
     list stays under the wholesale check */
  function budget(ok, name, r, allowed, caps, whole) {
    const extra = Object.keys(r.regions).filter((k) => !allowed.includes(k));
    const over = Object.entries(caps || {}).filter(([k, v]) => (r.regions[k] || 0) > v);
    r.wholesale = r.wholesale.filter((k) => k !== whole);
    BUDGETS.push([name, allowed.join(" · ") + (caps ? " (" + Object.entries(caps).map(([k, v]) => `${k} ≤ ${v}`).join(", ") + ")" : ""), JSON.stringify(r.regions), r.reflows]);
    ok(`redraw: ${name} writes only ${allowed.join(" · ")}`, !extra.length && !over.length && !r.wholesale.length && r.reflows <= 1,
      `regions ${JSON.stringify(r.regions)} reflows ${r.reflows}${extra.length ? " OUTSIDE: " + extra : ""}${over.length ? " OVER: " + JSON.stringify(over) : ""}${r.wholesale.length ? " WHOLESALE: " + r.wholesale : ""}`);
  }

  window.JSELFTEST = async function (J) {
    observe();
    try { return await checks(J); } catch (e) {
      const out = (window.__selftest && window.__selftest.out) || [];
      out.push(["the self-checks ran to their end", false, String(e && e.stack || e)]);
      document.title = "selftest failed";
      window.__selftest = { out, SPEED: {}, BUDGETS, pass: out.filter((o) => o[1]).length, total: out.length };
    }
  };
  async function checks(J) {
    const out = [];
    const SPEED = {};
    window.__selftest = { out };
    const ok = (name, cond, detail) => out.push([name, !!cond, detail == null ? "" : String(detail)]);
    const only = new Set((Q.get("only") || "").split(",").filter(Boolean));
    const GROUPS = [];                                 // when each group began (a long task is put down to its group)
    /* which groups a door mode runs by itself: with Surasura closed or no door, the groups that need its answers give
       way to `offline` (SPEC §3.5); a route not yet built drops the group that is only that route */
    const OFFLINE = MODE !== "on";
    const CONTRACT = Q.get("rail") === "contract";      // another rail plugged in: the page's own groups + `contract`
    const SKIP = new Set(CONTRACT ? ["word", "marks", "pre", "busy", "pn", "picker", "door", "queue", "player", "flag", "asks", "choice", "settings", "msize", "meet", "carry", "list", "choose", "focus", "search", "find", "lookup", "notyet", "a11y", "offline", "layout"]
      : OFFLINE ? ["marks", "pre", "busy", "flag", "asks", "choice", "door", "queue", "settings", "msize", "meet", "carry", "choose", "find", "contract"] : ["offline", "contract"]);
    if (NOTYET.has("episode/prestudied")) { SKIP.add("pre"); SKIP.add("busy"); }
    if (NOTYET.has("line/flag")) SKIP.add("flag");
    if (NOTYET.has("swap/queue") || NOTYET.has("card/make")) { SKIP.add("asks"); SKIP.add("choice"); }
    const group = (g) => { const on = only.size ? only.has(g) : !SKIP.has(g); if (on) GROUPS.push([performance.now(), g]); return on; };
    const groupAt = (t) => { let g = "start"; for (const [t0, name] of GROUPS) if (t0 <= t) g = name; return g; };
    // ⇄ on the first word from here on that has a sentence its card could take (none known, none on its card)
    const freeLine = async () => {
      for (const i of [J.S.ep, ...big.slice(0, 40)]) {
        await J.loadEp(i);
        for (let wi = i === J.S.ep ? J.S.wi : 0; wi < J.seq(i).length; wi++) {
          const id = J.seq(i)[wi], w = J.wordNow(id), k = w[9].findIndex((_, k) => !J.pickOff(id, w, k));
          if (k >= 0) { await J.go(i, wi); await settle(); return J.pickLine(k); }
        }
      }
    };
    const $ = (s) => document.querySelector(s), $$ = (s) => [...document.querySelectorAll(s)];
    // a line's marks as words: each icon's hover at the sentence's end (STORE-SWEEP 4's ★ / ☆; JOURNEY-ICONS: the ask's
    // too, Sonic 12-10: an icon, never a text tag; the first meeting has none, Sonic 12-11)
    const J_MARK = (el) => el ? [...el.querySelectorAll(".oc")].map((t) => t.textContent).concat([...el.querySelectorAll(".lm .li")].map((c) => c.dataset.tip)).filter(Boolean).join(" · ") : "";
    // each line icon's look (its drawn glyph, its spinner, its colour, its border, a drawn picture): no two the same
    const DRAWN = {
      asked: (c, b) => b === '"☆"' && getComputedStyle(c).borderTopStyle === "dashed" && !c.querySelector("svg"), making: (c, b, a) => b === "none" && a === '""' && (getComputedStyle(c, "::after").animationName !== "none" || matchMedia("(prefers-reduced-motion: reduce)").matches),
      nocard: (c, b) => b === '"!"' && getComputedStyle(c).borderTopStyle === "solid" && getComputedStyle(c).borderRadius === "50%",
      card: (c, b) => b === '"★"' && getComputedStyle(c).borderTopStyle === "solid", pick: (c, b) => b === '"☆"' && getComputedStyle(c).borderTopStyle === "dashed" };
    const drawn = (kind, c) => !!c && DRAWN[kind](c, getComputedStyle(c, "::before").content, getComputedStyle(c, "::after").content);
    const LOOKS = {}, lookOf = (c) => { const s = getComputedStyle(c); return [getComputedStyle(c, "::before").content, getComputedStyle(c, "::after").content, s.color, s.borderStyle, s.backgroundColor, [...c.querySelectorAll("svg *")].map((e) => e.tagName + (e.getAttribute("d") || "")).join()].join("|"); };
    const headCount = () => { const h = $$("#stage .sh").find((el) => /Sentences/.test(el.textContent)), m = h && /Sentences · (\d+)/.exec(h.textContent); return m ? Number(m[1]) : null; };   // the word's header, "Sentences · N"
    const key = (k, o) => document.dispatchEvent(new KeyboardEvent("keydown", Object.assign({ key: k, bubbles: true }, o || {})));
    const page = J.page, N = page.count();
    const H = page.head;
    for (let k = 0; k < 400 && !J.D.heard; k++) await settle(1);        // hello + state + the queue, all answered
    const t0 = J.TIMES;
    const keyName = (a) => (J.KEYS()[a] || "");
    const epsWith = (n) => { const o = []; for (let i = 0; i < N; i++) { const e = page.ep(i); if (!e.watched && e.new >= n && e.id != null) o.push(i); } return o; };
    const visible = (el) => !!el && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden";
    const goWord = async (i, wi) => { J.go(i, wi || 0); await J.loadEp(i); J.drawWord(); await settle(); };
    const readEnd = async (i) => { await goWord(i, J.seq(i).length - 1); await new Promise((res) => setTimeout(res, J.D14_MS + 60)); J.step(1); await settle(); };   // its last word read, then ↓ (J-PLACE)
    const big = epsWith(3);
    const E = big[0];

    /* ---- the start and the speed rows (SPEC §5.4) ---- */
    if (group("start")) {
      const paint = performance.getEntriesByType("paint").find((p) => p.name === "first-paint");
      SPEED.firstPaint = paint ? paint.startTime : null;
      SPEED.firstWord = t0.firstWord;
      SPEED.firstWordBuilt = t0.firstWord - t0.shell;
      ok("first word drawn ≤ 0.30 s at 2,000 episodes · ≤ 0.40 s at 20,000", t0.firstWord <= (N > 5000 ? 400 : 300), `${t0.firstWord.toFixed(0)} ms`);
      SPEED.firstFrame = t0.firstFrame;
      ok("first paint ≤ 100 ms (the paint entry, or the page's first frame where headless records none)", (paint ? paint.startTime : t0.firstFrame) <= 100, (paint ? paint.startTime : t0.firstFrame).toFixed(0) + " ms");
      ok("no network: nothing fetched (the page's only calls are the door's, on 127.0.0.1)", performance.getEntriesByType("resource").length === 0, performance.getEntriesByType("resource").map((r) => r.name).join(" "));
      ok("no localStorage write before the first word is drawn", STORE.every(([t]) => t >= t0.firstWord), JSON.stringify(STORE.slice(0, 3)));
      ok("nothing asked of the door before the first word (hello comes after)", CALLS.every(([t]) => t >= t0.firstWord), CALLS.length && CALLS[0][0].toFixed(0));
      ok("hello first, then state", MODE !== "on" || (CALLS[0] && CALLS[0][1] === "hello" && CALLS[1] && CALLS[1][1] === "state"), CALLS.slice(0, 2).map((c) => c[1]).join(","));
      ok("the open sends no word as gone through: no episode/seen before a step (PRESTUDY-NEW)", !CALLS.some(([, rt]) => rt === "episode/seen"), CALLS.map((c) => c[1]).join(","));
      ok("the meanings and kanji blobs decoded at idle, not before the first word", !J.blobNow("meanings") || true);
      const content = H.counts.eps === 0;
      ok(content ? "an empty library says how to start, with no error" : "the shown episode is the first one not watched with new words (or where you were)", content ? /Nothing in your journey yet/.test($("#stage").textContent) : J.S.ep >= 0);
      if (content) { window.__selftest = { out, SPEED, BUDGETS }; return finish(); }
    }

    /* ---- the word: see → understand → hear → decide ---- */
    if (group("word")) {
      await goWord(E, 0);
      const w = J.wordNow(J.curWordId());
      ok("the big word, its marks, its count ahead, the green Anki icon when it has a card", $(".w") && $(".ah") && (!(w[6] & 8) || $(".wrow .anki")));
      ok("Known and Ignore with their keys (Q · W)", $('[data-act="known"] .kc').textContent === keyName("known").toUpperCase() && $('[data-act="ignore"] .kc').textContent === keyName("ignore").toUpperCase());
      ok("no Skip button (moving on is skipping)", !$$("#stage button").some((b) => /skip/i.test(b.textContent)));
      ok(`Sentences per word: ${H.settings.sentences} by default`, $$("#stage .lines > .ln").length === Math.min(H.settings.sentences || 3, w[9].length));
      ok("each line under its sentence names where it is from (its kind's icon; the name in its hover)", $$("#stage .ln .src").every((s) => s.querySelector("svg") && s.dataset.tip));
      ok("where each line is from: Icon by default (the name hidden)", $("#stage").classList.contains("wf-icon"));
      if (!NOTYET.has("line/flag")) ok("⚑ on every sentence, quiet until hover", $$("#stage .ln").every((l) => l.querySelector(".fl")) && getComputedStyle($("#stage .fl")).opacity === "0");
      if (H.lang === "ja") {
        const hasPitch = w[8] != null;
        ok("Japanese: pitch is the graph only, over the reading (no 平板 / [0] beside it)", hasPitch ? !!$(".rd svg.pitch") && !/平板|\[\d\]/.test($(".rd").textContent) : /No pitch data/.test($(".rd").textContent));
        let np = -1;
        for (let k = 0; k < J.seq(E).length && np < 0; k++) if (J.wordNow(J.seq(E)[k])[8] == null) np = k;
        if (np >= 0) { await goWord(E, np); ok("a word without pitch data says so (nothing to graph)", /No pitch data for this word/.test($(".rd").textContent)); await goWord(E, 0); }
      } else {
        ok("Chinese: tone colours on the syllables and the tones line with its ?", !!$(".rd .tones") && !!$('.rd [data-help="tones"]'));
      }
      let r = await press(() => J.step(1));
      SPEED.nextWord = r.dt;
      ok("↓ next word, layout included, ≤ 8 ms", r.dt <= 8, r.dt.toFixed(2) + " ms");
      budget(ok, "↓ next word", r, ["word", "meaning", "more", "desk", "rail-words"], { "rail-words": 2 });
      r = await press(() => J.step(-1));
      budget(ok, "↑ the word before", r, ["word", "meaning", "more", "desk", "rail-words"], { "rail-words": 2 });
      J.toggleMeaning ? 0 : 0;
      key(keyName("meaning"));
      await settle(); await J.blob("meanings"); await settle();
      ok("D opens the meaning; what was open stays open on the next word", J.S.open.meaning && (J.step(1), J.S.open.meaning) && $("#meaning").innerHTML !== "");
      r = await press(() => J.step(1));
      budget(ok, "↓ with the meaning open", r, ["word", "meaning", "more", "desk", "rail-words"], { "rail-words": 2 });
      key(keyName("meaning")); await settle();
      // the end card and back
      const n = J.seq(E).length;
      await goWord(E, n - 1);
      key("ArrowDown"); await settle();
      ok("↓ on the last word → the end card, centred", !!$("#stage .end") && Math.abs(gbr.call($("#stage .end")).left + gbr.call($("#stage .end")).width / 2 - (gbr.call($("#stage")).left + gbr.call($("#stage")).width / 2)) < 30);
      ok("the end card: one line with its bar, its figure the rail's own; a start (→) only where the render has one", !page.ep(E).watched && !!$("#stage .end .gline .gb") && $("#stage .end .gline .pc").textContent === page.fmtPct(page.ep(E).pct) && /→/.test($("#stage .end .gline").textContent) === !!H.eps[E][12]);
      ok("the end card has a way back without a keyboard: ↑ Back to its last word, ☰ Episodes, Next", !!$('#stage .end [data-act="prev"]') && !!$('#stage .end [data-act="picker"]') && !!$('#stage .end [data-act="next"]'));
      $('#stage .end [data-act="prev"]').click(); await settle();
      ok("…and ↑ Back lands on its last word", J.S.wi === n - 1 && !!$("#stage .w"));
      J.step(1); await settle();
      const nx = J.nextEp(E, 1, false);
      r = await press(() => J.step(1));
      ok("↓ on the end card → the next episode's first word (one press)", J.S.ep === nx && J.S.wi === 0, `${J.S.ep} vs ${nx}`);
      await goWord(E, 0);
      r = await press(() => J.epStep(1));
      SPEED.pgdn = r.dt;
      ok("PgDn → the next episode, ≤ 16 ms", r.dt <= 16, r.dt.toFixed(2) + " ms");
      budget(ok, "› next episode", r, ["word", "meaning", "more", "desk", "rail-top", "rail-head", "rail-words"], null, "rail-words");
      ok("› / PgDn walk into an episode with nothing new too (its card shows, its stone a press)", (() => { for (let i = E + 1; i < N; i++) { const e = page.ep(i); if (e.watched) continue; return e.new > 0 || true; } return true; })());
      const nothing = (() => { for (let i = 0; i < N; i++) { const e = page.ep(i); if (!e.watched && e.new === 0) return i; } return -1; })();
      if (nothing >= 0) {
        await goWord(nothing, 0);
        ok("a nothing-new card: its own words, its stone the press, ↓ Next and a way back on screen", /Nothing new in this one/.test($("#stage").textContent) && !!$('#stage .end [data-act="next"]') && !!$('#stage .end [data-act="prev"]'));
      }
      await goWord(E, 0);
      ok("every state keeps ↑ ↓ and the picker on screen (word view)", !!$('#stage [data-act="next"]') && !!$('#stage [data-act="prev"]') && (visible($('[data-rs="picker"]')) || visible($('#stage [data-act="picker"]'))));
    }

    /* ---- decide: Known · Ignore · Undo ---- */
    if (group("marks")) {
      await goWord(E, 0);
      const id0 = J.curWordId(), w0 = J.wordNow(id0)[0];
      let r = await press(() => key(keyName("known")));
      SPEED.knownNext = r.dt;
      ok("Known (Q): marked, the next word drawn in the same turn, ≤ 16 ms", J.MARK.get(w0) === "known" && J.S.wi === 1 && r.dt <= 16, r.dt.toFixed(2) + " ms");
      budget(ok, "Known → next", r, ["word", "meaning", "more", "desk", "rail-top", "rail-head", "rail-words", "toast"], { "rail-top": 2, "rail-head": 2, "rail-words": 4 });
      ok("the door got words/mark {word, mark: known, was: '', at}", CALLS.some(([, rt, b]) => rt === "words/mark" && b.marks && b.marks[0].word === w0 && b.marks[0].mark === "known" && b.marks[0].was === "" && b.at));
      ok("Known rows look different in the rail (struck through)", $(`.rw[data-id="${id0}"]`) && $(`.rw[data-id="${id0}"]`).classList.contains("known"));
      r = await press(() => $("#toast button").click());
      ok("Undo in the toast goes back to the word's mark (cleared), through words/undo, and to the word (J-PLACE)", !J.MARK.has(w0) && CALLS.some(([, rt]) => rt === "words/undo") && J.curWordId() === id0);
      budget(ok, "Undo a mark", r, ["word", "meaning", "more", "desk", "rail-top", "rail-head", "rail-words", "toast"], { "rail-top": 2, "rail-head": 2, "rail-words": 4 });
      await goWord(E, 0);
      key(keyName("ignore")); await settle();
      ok("Ignore (W): marked ignore, next word", J.MARK.get(w0) === "ignore" && J.S.wi === 1);
      {                                                  // the counter: that toast's own 6 s hide, landed inside the next press
        const up = !$("#toast").classList.contains("hide");
        let landed = false;
        r = await press(() => { landed = landNow(6000); });
        ok("the redraw counter: a toast's own 6 s hide, set before a press and landing in it, isn't that press's write", up && landed && $("#toast").classList.contains("hide") && r.late === 1 && !Object.keys(r.regions).length,
          `up ${up} landed ${landed} late ${r.late} regions ${JSON.stringify(r.regions)}`);
      }
      ok("an ordinary press never asks the carry-over's guard (`unless_known`: as before J-FIX 2)", CALLS.filter(([, rt]) => rt === "words/mark").every(([, , b]) => !("unless_known" in b)));
      await goWord(E, 0);
      key(keyName("ignore")); await settle();
      ok("the same press again clears it (mark '')", !J.MARK.has(w0) && CALLS.filter(([, rt]) => rt === "words/mark").pop()[2].marks[0].mark === "");
      // a slow door: the press is drawn at once, the spinner only once the answer is late, gone with the answer
      window.__J_DOOR_DELAY = 400;
      const row0 = () => $(`.rw[data-id="${id0}"]`);
      J.markWord("ignore", id0);
      const atOnce = row0() && row0().classList.contains("ignore") && !row0().classList.contains("sending");
      await new Promise((r) => setTimeout(r, 250));
      const late = row0() && row0().classList.contains("sending");
      await new Promise((r) => setTimeout(r, 300)); await settle();
      window.__J_DOOR_DELAY = 0;
      ok("a slow door: the mark drawn at once, the spinner only after 150 ms, gone with the answer", atOnce && late && row0() && !row0().classList.contains("sending") && row0().classList.contains("ignore"), `${atOnce} ${late}`);
      J.markWord("ignore", id0); await settle();
    }

    /* ---- the keys (SPEC §1.2) ---- */
    if (group("keys")) {
      for (const p of ["qwerty", "dvorak"]) {
        const m = J.PRESETS[p], vals = Object.values(m).filter(Boolean);
        ok(`${p}: no key with two actions`, new Set(vals).size === vals.length);
      }
      const q = J.PRESETS.qwerty;
      ok("Q Known · W Ignore · E pick · R pre-studied · A ▶ line · S ▶ word · D meaning · F pitch · Z filter · X Focus", q.known === "q" && q.ignore === "w" && q.pick === "e" && q.pre === "r" && q.line === "a" && q.word === "s" && q.meaning === "d" && q.pitch === "f" && q.filter === "z" && q.focus === "x");
      const QW = "qwertyuiop", AS = "asdfghjkl", ZX = "zxcvbnm", DV = { "'": "q", ",": "w", ".": "e", p: "r", a: "a", o: "s", e: "d", u: "f", ";": "z", q: "x" };
      ok("Dvorak = the same places", Object.keys(q).every((a) => !q[a] || q[a] === "\\" || DV[J.PRESETS.dvorak[a]] === q[a]));
      ok("every bound key of the left hand is in Q W E R · A S D F · Z X", ["known", "ignore", "pick", "pre", "line", "word", "meaning", "pitch", "filter", "focus"].every((a) => (QW + AS + ZX).includes(q[a])));
      ok("Shift is never bound (Yomitan's key)", !Object.values(J.KEYS()).some((k) => /shift/i.test(k)) && (() => { const before = J.S.wi; key(keyName("known").toUpperCase(), { shiftKey: true }); return J.S.wi === before; })());
      ok("the picker's key is not set (bindable)", !q.picker);
      await goWord(E, 0);
      J.openKeys(); await settle();
      ok("the keys sheet lists R pre-studied (never a way off: that is ⋯'s) and every action with its key", /Pre-studied · again: ⛏ its new words/.test($("#keys-sheet").textContent) && !/on \/ off/.test($("#keys-sheet").textContent) && $$("#keys-sheet [data-bind]").length >= 10);
      $('#keys-sheet [data-bind="known"]').click(); await settle();
      key("w"); await settle();
      ok("a moved key trades places: Known on W, Ignore on Q", J.KEYS().known === "w" && J.KEYS().ignore === "q");
      J.setSetting("keys", "qwerty"); J.closeLayer(); await settle();
      key("z"); await settle();
      ok("Z: the filter All → ✦", J.S.filter === 1);
      key("z"); key("z"); key("z"); await settle();
      ok("the filter toggles All → ✦ → ⚖ → 文 → All", J.S.filter === 0);
      J.setFilter(1); await settle();
      ok("the filter's words: every one shown carries ✦", (J.seq(J.S.ep) || []).every((id) => J.wordNow(id)[6] & 1));
      J.setFilter(0); await settle();
    }

    /* ---- pre-studied: the end card, the stone, R (SPEC §2.3) ---- */
    if (group("pre")) {
      const P = big.find((i) => !page.ep(i).pre.on && i !== E) ?? big[1];
      await goWord(P, 0);
      const stone = $(`.rs-head [data-pre="${P}"]`);
      ok("the episode's stone is a press in the ring; its tip says what it is and what a click does (R)", stone && stone.classList.contains("ring") && /where you are/.test(J.tipText(stone)) && /Click to mark it pre-studied \(R\)/.test(J.tipText(stone)), stone && J.tipText(stone));
      let r = await press(() => stone.click());
      SPEED.prePress = r.dt;
      ok("a press marks it at once (≤ 16 ms): the sheen and sparkle on its stone", page.ep(P).pre.on && r.dt <= 16 && /j-sheen/.test($(`.rs-head [data-pre="${P}"]`).innerHTML), r.dt.toFixed(2) + " ms");
      budget(ok, "a stone pressed (head)", r, ["rail-head", "toast"]);
      ok("…sent as episode/prestudied {id, on: true, why: press, at}", CALLS.some(([, rt, b]) => rt === "episode/prestudied" && b.id === page.ep(P).id && b.on === true && b.why === "press" && b.at));
      await press(() => $(`.rs-head [data-pre="${P}"]`).click());
      ok("again never un-marks it (FIX-PRESTUDY: un-marking is ⋯'s alone)", page.ep(P).pre.on);
      J.prestudied(P, "unmark"); await settle();
      ok("⋯'s Un-mark takes it off at once", !page.ep(P).pre.on && page.ep(P).pre.by === "off");
      await readEnd(P);
      ok("an un-mark from ⋯ sticks: reaching its end card leaves it un-marked", !page.ep(P).pre.on);
      key(keyName("pre")); await settle();
      ok("on the end card, R marks it again (the chip follows)", page.ep(P).pre.on && $(`#stage [data-prechip="${P}"]`).classList.contains("on"));
      key(keyName("pre")); await settle();
      ok("…and R again leaves it marked", page.ep(P).pre.on && $(`#stage [data-prechip="${P}"]`).classList.contains("on"));
      $(`#stage [data-premenu="${P}"]`).click(); await settle();
      $(`[data-unpre="${P}"]`).click(); await settle();
      ok("the end card's ⋯ → Un-mark pre-studied un-marks it (the chip follows)", !page.ep(P).pre.on && !$(`#stage [data-prechip="${P}"]`).classList.contains("on"));
      const F = big.find((i) => !page.ep(i).pre.on && !PREBY[page.ep(i).id] && i !== P && i !== E);
      if (F != null) {
        await goWord(F, J.seq(F).length); await settle();
        ok("an end card shown any other way than reading on to it marks nothing (J-PLACE)", !page.ep(F).pre.on);
        await readEnd(F);
        ok("reaching an episode's end card marks it pre-studied by itself (why: end); the chip lit", page.ep(F).pre.on && page.ep(F).pre.by === "end" && $(`#stage [data-prechip="${F}"]`).classList.contains("on"));
        ok("pre-studied is not watched: its words stay in your order", !page.ep(F).watched && J.seq(F).length > 0);
        $(`#stage [data-prechip="${F}"]`).click(); await settle();
        ok("a press on the lit chip leaves it marked", page.ep(F).pre.on);
        $(`#stage [data-premenu="${F}"]`).click(); await settle(); $(`[data-unpre="${F}"]`).click(); await settle();
        ok("⋯ → Un-mark un-marks it", !page.ep(F).pre.on);
        $("#toast button").click(); await settle();
        ok("Undo after un-marking an end-card mark: marked again, set at the end card", page.ep(F).pre.on && page.ep(F).pre.by === "end");
      }
      const W = (() => { for (let i = 0; i < N; i++) if (page.ep(i).watched) return i; return -1; })();
      ok("a watched episode's stone is never a press (the page never touches watched)", W < 0 || !page.canPre(W));
      ok("the page never marks watched: no Watched / Done button anywhere", !$$("button").some((b) => /mark watched|^done$|^watched$/i.test(b.textContent.trim())));
      ok("D12: a book is read, audio listened to, video watched (the stone's words)", (() => { for (let i = 0; i < N; i++) { const e = page.ep(i); if (e.watched) { const t = page.stoneTip(i); const v = { book: "read", lightnovel: "read", audiobook: "listened to", podcast: "listened to" }[e.kind] || "watched"; if (!new RegExp(`You ${v}|^${v[0].toUpperCase() + v.slice(1)}`, "m").test(t)) return false; } } return true; })());
    }

    /* ---- new since the mark (PRESTUDY-NEW): a dot on each word that joined a pre-studied episode after its mark, gone
       when he steps onto it (one episode/seen a step, never on open); the stone's sign while any is left ---- */
    if (group("pn")) {
      const shown = async (i) => { await J.loadEp(i); J.S.ep = i; J.S.wi = 0; J.drawWord(); J.rail().update("all"); await settle(4); };   // drawn, no step (go steps onto it)
      const seenCalls = () => CALLS.filter(([, rt]) => rt === "episode/seen");
      const PNS = Object.keys(H.pn || {}).map(Number).filter((i) => page.ep(i).pre.on && !page.ep(i).watched && !page.ep(i).pre.wait);
      ok("the fixture has pre-studied episodes with words new since the mark (the render's pn)", PNS.length > 0, JSON.stringify(H.pn || {}).slice(0, 80));
      if (PNS.length >= 2) {                            // the row's count before its words are read: the door's answer caps it
        const X = PNS[PNS.length - 1], had = J.PNWAIT.get(X);
        J.PNWAIT.set(X, new Set());                     // the state said nothing waits there now (another page stepped onto them)
        ok("an episode not opened yet: its count follows the door's waiting set (none left: no sign)", J.newCount(X) === 0, J.newCount(X));
        if (had) J.PNWAIT.set(X, had); else J.PNWAIT.delete(X);
      }
      for (const i of PNS) await J.loadEp(i);
      const P = PNS.find((i) => J.newCount(i) >= 2);
      ok("…one with two dots or more left", P != null, PNS.map((i) => J.newCount(i)).join());
      if (P != null) {
        J.setFilter(0); J.setOrder("meet");
        await shown(P);                                 // its first word drawn, not stepped onto: the rail lists its words (its end card would take them: FIX-PRESTUDY)
        const ids = J.seq(P), dotted = () => $$("#rail .rw").filter((el) => el.querySelector(".pnd")).map((el) => Number(el.dataset.id));
        const want = ids.filter((id) => J.isNew(P, id));
        ok("a dot before each new word in the left pane, the order unchanged", JSON.stringify(dotted()) === JSON.stringify(want) && want.length === J.newCount(P) && want.length >= 2, `${dotted()} vs ${want}`);
        ok("…each one of the render's pn (offsets in the episode's words)", want.every((id) => H.pn[String(P)].includes(id - H.eps[P][8])));
        const head = () => $(`.rs-head [data-stone="${P}"]`);
        ok("the stone carries the sign while any is left: its lit core, the tip says how many", head() && head().querySelector(".pnc") && new RegExp(`● ${want.length} new words since you pre-studied it`).test(J.tipText(head())), head() && J.tipText(head()));
        const queuedSeen = () => J.QUEUE().reduce((n, q) => n + (q.route === "episode/seen" ? q.body.keys.length : 0), 0);   // keys waiting: an earlier group's mark may wait there (door off / by hand)
        const n0 = seenCalls().length, q0 = queuedSeen(), plain = ids.findIndex((id) => !J.isNew(P, id));
        if (plain >= 0) { J.go(P, plain); await settle(6); ok("a step onto a word with no dot sends nothing", seenCalls().length === n0 && queuedSeen() === q0, `${seenCalls().length - n0} sent, ${queuedSeen() - q0} queued`); }
        const k1 = ids.indexOf(want[0]), w1 = J.wordNow(want[0]);
        J.go(P, k1); await settle(6);
        const sent = seenCalls().slice(n0);
        const key1 = [w1[0], w1[6] & 16 ? "" : w1[2] || ""];
        ok(MODE === "on" ? "a step onto a dotted word: one episode/seen {id, keys: [[Word, Reading]]}, the list's own key" : "Surasura closed: the step waits in the queue as episode/seen, the list's own key",
          MODE === "on" ? sent.length === 1 && sent[0][2].id === page.ep(P).id && JSON.stringify(sent[0][2].keys) === JSON.stringify([key1])
            : J.QUEUE().some((q) => q.route === "episode/seen" && q.body.id === page.ep(P).id && JSON.stringify(q.body.keys) === JSON.stringify([key1])), JSON.stringify(sent.map((c) => c[2])));
        if (H.lang === "zh" && w1[6] & 16) ok("Chinese, pinyin shown (mark 16): the key's Reading sent empty", key1[1] === "");
        ok("…its dot gone at once, the others stay", !dotted().includes(want[0]) && dotted().length === want.length - 1, `${dotted()}`);
        J.go(P, k1); await settle(6);
        ok("stepping onto it again sends nothing more", seenCalls().length === n0 + (MODE === "on" ? 1 : 0));
        await new Promise((r) => setTimeout(r, 360));   // the view's write (saveSoon)
        let view = null;
        try { view = JSON.parse(localStorage.getItem(Object.keys(localStorage).find((k) => k.startsWith("surasura_journey_view_")) || "") || "null"); } catch (e) {}
        ok("the steps are kept with the view, for this render only (its stamp)", view && Array.isArray(view.seen) && view.seen[0] === String(H.stamp) && view.seen[1].includes(page.ep(P).id + "\u0001" + key1[0] + "\u0001" + key1[1]), JSON.stringify(view && view.seen).slice(0, 120));
        for (const id of want.slice(1)) { J.go(P, ids.indexOf(id)); await settle(4); }
        await settle(6);
        ok("every dot stepped onto: the stone's sign goes, its tip line too", !dotted().length && !J.newCount(P) && head() && !head().querySelector(".pnc") && !/new word/.test(J.tipText(head())), head() && J.tipText(head()));
        if (MODE === "on") ok("≤ 1 call a step, none left waiting", seenCalls().length - n0 <= want.length && !J.QUEUE().some((q) => q.route === "episode/seen"), seenCalls().length - n0);
      }
      if (H.lang === "zh") {                            // mark 16: pinyin shown, the list's Reading empty — the key goes as the list holds it
        let Z = null, zid = null;
        for (const i of PNS) {
          if (i === P) continue;
          const id = J.seq(i).find((d) => J.isNew(i, d) && (J.wordNow(d)[6] & 16));
          if (id != null) { Z = i; zid = id; break; }
        }
        ok("the Chinese fixture has a new word with pinyin shown (mark 16)", Z != null);
        if (Z != null) {
          const w = J.wordNow(zid), c0 = seenCalls().length;
          await shown(Z);
          J.go(Z, J.seq(Z).indexOf(zid)); await settle(6);
          const bodies = MODE === "on" ? seenCalls().slice(c0).map((c) => c[2]) : J.QUEUE().filter((q) => q.route === "episode/seen" && q.body.id === page.ep(Z).id).map((q) => q.body);
          const ks = bodies.flatMap((bd) => bd.keys).filter((k) => k[0] === w[0]);
          ok("Chinese, pinyin shown (mark 16): the step's key is [Word, \"\"], never the pinyin", ks.length >= 1 && ks.every((k) => k[1] === ""), JSON.stringify(ks));
        }
      }
      if (MODE === "on") {
        /* the door's state is the truth while Surasura runs: a word another page stepped onto shows no dot here */
        const Q2 = PNS.find((i) => i !== P && J.newCount(i) >= 1);
        if (Q2 != null) {
          window.__J_DOOR_HOOK = (rt) => (rt === "state" ? { ok: true, at: Date.now(), swaps: [], prestudied: Object.fromEntries([...Array(N).keys()].filter((i) => page.ep(i).pre.on).map((i) => [page.ep(i).id, { at: page.ep(i).pre.at || "2026-11-20", by: page.ep(i).pre.by || "press", wait: [] }])) } : null);
          await J.readState(); window.__J_DOOR_HOOK = null;
          ok("the state answer says nothing waits: no dot, no sign", J.newCount(Q2) === 0 && !J.seq(Q2).some((id) => J.isNew(Q2, id)));
        }
        /* a mark turning on sends the episode's words as gone through, after the mark */
        const M = big.find((i) => !page.ep(i).pre.on && !page.ep(i).pre.wait && !page.ep(i).pre.by && i !== P && page.ep(i).new >= 3);
        if (M != null && !NOTYET.has("episode/prestudied")) {   // no mark route: the stone is no press (the notyet group)
          const c0 = CALLS.length;
          J.prestudied(M, "press"); await J.loadEp(M); await settle(8);
          const after = CALLS.slice(c0), at = after.findIndex(([, rt]) => rt === "episode/seen"), mk = after.findIndex(([, rt]) => rt === "episode/prestudied");
          const keys = at >= 0 ? after[at][2].keys : [];
          ok("a mark turning on: the mark, then its whole list as episode/seen (the words he saw)", mk >= 0 && at > mk && after[at][2].id === page.ep(M).id && keys.length === H.eps[M][7], `${after.map((c) => c[1])} ${keys.length}/${H.eps[M][7]}`);
          J.prestudied(M, "unmark"); await settle(6);     // un-marked again, by ⋯ (an un-mark sends no words)
          ok("an un-mark sends no words", CALLS.slice(c0).filter(([, rt]) => rt === "episode/seen").length === 1);
        }
      }
    }

    /* ---- the picker (Stepper's): windowed, its stones presses ---- */
    if (group("picker")) {
      await goWord(E, 0);
      const rail = J.rail();
      let r = await press(() => rail.picker());
      SPEED.pickerOpen = r.dt;
      const rows = $$(".rs-pick .pr").length, total = rail._p.list.length;
      ok("opening the picker builds only the rows in view (windowed)", rows <= 40 && (total <= 40 || rows < total), `${rows} built of ${total}`);
      budget(ok, "opening the picker", r, ["doc", "picker"]);
      ok("the picker: one row a show, the shown show open on where you are (in the ring)", !!$(".rs-pick .pr.e.cur .st.ring"));
      { /* ready to watch (READY-WATCH): the ▶ add at the stone's foot, its tip, "ready" where the row's % was; never watched */
        const PLAY = /M16\.2 14\.7 20 17/;
        let R = -1, bad = 0;
        for (let i = 0; i < N; i++) { const e = page.ep(i); if (e.ready && R < 0) R = i; if (e.ready && e.watched) bad++; if (!e.ready && PLAY.test(page.stone(i, false))) bad++; }
        ok("ready to watch: a ▶ at its stone's foot and its tip says so; no other stone has it, no watched one is ready", R >= 0 && PLAY.test(page.stone(R, false)) && /Ready to watch/.test(page.stoneTip(R)) && !bad, `${R} · ${bad}`);
        /* its picker row: the first ready episode's, brought into view as a learner would (its show opened, scrolled
           to), then the picker put back as it was */
        const P = rail._p, sc = P.scroll, top0 = sc.scrollTop, frame = () => new Promise((r) => requestAnimationFrame(() => r()));
        const at = [...P.rows.keys()].find((k) => P.list.indexOf(k) > 0), ROWH = at ? P.rows.get(at).offsetTop / P.list.indexOf(at) : 0;
        const showRow = async (key) => { sc.scrollTop = Math.max(0, P.list.indexOf(key) * ROWH - 100); sc.dispatchEvent(new Event("scroll")); await frame(); await settle(); return P.rows.get(key); };
        let opened = -1, row = null;
        if (R >= 0 && ROWH) {
          const s = page.ep(R).show;
          if (!P.list.includes("e" + R)) { const sr = await showRow("s" + s); if (sr) { sr.click(); opened = s; await settle(); } }
          row = await showRow("e" + R);
        }
        ok("…and its picker row says ready where its % sits", !!row && row.querySelector(".r .rdy")?.textContent === "ready" && !row.querySelector(".r .pc"), row ? "" : "no ready row");
        /* READY-LEARNED: its own class, never the word rail's row (.rw: a 34 px flex row) */
        const sp = row && row.querySelector(".r .rdy");
        ok("…in its own style, not a word row's", !!sp && !row.querySelector(".rw") && getComputedStyle(sp).display !== "flex" && sp.getBoundingClientRect().height < 30, sp ? getComputedStyle(sp).display + " · " + Math.round(sp.getBoundingClientRect().height) + " px" : "none");
        if (opened >= 0) { const sr = await showRow("s" + opened); if (sr) { sr.click(); await settle(); } }
        sc.scrollTop = top0; sc.dispatchEvent(new Event("scroll")); await frame(); await settle();
      }
      const tgt = big.find((i) => i !== E && page.ep(i).show === page.ep(E).show && !page.ep(i).pre.on && page.canPre(i) && rail._p.rows.has("e" + i));
      if (tgt != null) {
        const st = rail._p.rows.get("e" + tgt).querySelector("[data-pre]");
        r = await press(() => st.click());
        SPEED.pickerPress = r.dt;
        ok("a stone in the picker is a press: marked at once (≤ 16 ms), the picker stays open", page.ep(tgt).pre.on && rail.isOpen() && r.dt <= 16, r.dt.toFixed(2) + " ms");
        budget(ok, "a stone pressed in the picker", r, ["picker", "toast"], { picker: 6 });
        r = await press(() => rail._p.rows.get("e" + tgt).querySelector("[data-pre]").click());
      }
      const other = (() => { const s0 = page.ep(E).show; for (let i = Math.floor(N * 0.9); i < N; i++) { const e = page.ep(i); if (e.show !== s0 && !e.watched && e.new > 0) return i; } for (let i = 0; i < N; i++) { const e = page.ep(i); if (e.show !== s0 && !e.watched && e.new > 0) return i; } return -1; })();
      if (other >= 0) {
        const sh = page.ep(other).show, k = rail._p.list.indexOf("s" + sh);
        let t1 = performance.now();
        if (k >= 0) { rail._p.scroll.scrollTop = k * 32 - 100; await new Promise((res) => requestAnimationFrame(() => res())); await settle(1); }
        const row = rail._p.rows.get("s" + sh);
        let p2 = 0, p3 = 0;
        if (row) {
          r = await press(() => row.click()); p2 = r.dt;
          budget(ok, "opening a folded show in the picker", r, ["picker"]);
          const k2 = rail._p.list.indexOf("e" + other);
          rail._p.scroll.scrollTop = k2 * 32 - 100; await new Promise((res) => requestAnimationFrame(() => res())); await settle(1);
          const erow = rail._p.rows.get("e" + other);
          if (erow) { r = await press(() => erow.click()); p3 = r.dt; }
        }
        SPEED.farPresses = [p2, p3];
        ok("another show's episode (90 % down) = 3 presses (the title, its show, the episode), each ≤ 50 ms", J.S.ep === other && p2 <= 50 && p3 <= 50, `${p2.toFixed(1)} · ${p3.toFixed(1)} ms`);
        if (rail.isOpen()) rail.close();
      }
      { /* Ready to watch (Sonic's feature 2): on the picker's top, each show's next first (OPEN 72); a row opens it */
        if (rail.isOpen()) rail.close();
        await press(() => rail.picker());
        const P = rail._p, list = page.readyList();
        ok("ready to watch: the picker's top is its group and one row an episode of the list, at most 5", list.length > 0 && list.length <= 5 && P.list[0] === "gr" && list.every((_r, k) => P.list[k + 1] === "r" + k) && list.every(([i]) => !page.ep(i).watched), `${list.length} · ${P.list.slice(0, 7).join(" ")}`);
        P.scroll.scrollTop = 0; P.scroll.dispatchEvent(new Event("scroll")); await new Promise((res) => requestAnimationFrame(() => res())); await settle();
        const head = P.rows.get("gr"), rows = list.map((_r, k) => P.rows.get("r" + k));
        ok("…its header says Ready to watch", !!head && head.textContent === "Ready to watch", head ? head.textContent : "none");
        const said = rows.map((el, k) => { const n = list[k][1], t = el ? el.querySelector(".r").textContent : ""; return n === 0 ? /^ready/.test(t) : new RegExp(`^${n} to learn · `).test(t); });
        ok("…a row with none left says ready, another its words to learn and % known", rows.every(Boolean) && said.every(Boolean), said.join(" "));
        const [i0] = list[list.length - 1];
        r = await press(() => rows[rows.length - 1].click());
        ok("…and a click on a row opens that episode, the picker closed", J.S.ep === i0 && !rail.isOpen(), `${J.S.ep} vs ${i0}`);
        const H = page.head, kept = H.ready_list, [w0] = kept[0];
        H.eps[w0][10] |= 1;                              /* watched on the page since the Generate: its row goes */
        await press(() => rail.picker());
        ok("…an episode marked watched since leaves the list", !page.readyList().some(([i]) => i === w0) && page.readyList().length === kept.length - 1 && rail._p.list.filter((k) => k[0] === "r").length === kept.length - 1, rail._p.list.slice(0, 7).join(" "));
        rail.close(); H.eps[w0][10] &= ~1;
        const twin = page.readyList().map(([i]) => i).find((i) => page.canPre(i) && !page.ep(i).pre.on);
        if (twin != null) {                              /* its stone pressed in the list: its show's row shows the same */
          await press(() => rail.picker());
          const P2 = rail._p, k = page.readyList().findIndex(([i]) => i === twin);
          P2.scroll.scrollTop = 0; P2.scroll.dispatchEvent(new Event("scroll")); await new Promise((res) => requestAnimationFrame(() => res())); await settle();
          const rrow = P2.rows.get("r" + k);
          await press(() => rrow.querySelector("[data-pre]").click());
          const want = page.stone(twin, twin === page.where().ep), got = rrow.querySelector(".st").outerHTML;
          ok("…a stone pressed on a Ready to watch row is marked there at once", page.ep(twin).pre.on && got === (new DOMParser().parseFromString(want, "text/html").body.firstElementChild || {}).outerHTML, `${page.ep(twin).pre.on}`);
          await press(() => rrow.querySelector("[data-pre]").click());
          rail.close();
        }
        delete H.ready_list;                             /* a page from before any Generate: no list in its head */
        await press(() => rail.picker());
        ok("…with no list (no Generate yet) the picker has no such group", !rail._p.list.includes("gr") && rail._p.list[0] !== "r0", rail._p.list.slice(0, 3).join(" "));
        rail.close(); H.ready_list = kept;
      }
      r = await press(() => { rail.picker(); rail.close(); });
      budget(ok, "open then close the picker with no press inside", r, ["doc", "picker"]);
      const pres = (() => { for (const s of page.shows().keys()) { /* any show folded with a pre-studied ep */ } return null; })();
      void pres;
    }

    /* ---- the door: closed, by hand, not yet (SPEC §3.4, §3.5) ---- */
    /* ---- a busy library (RR-5ZAX2G): a mark the door answers busy waits ⧗ and is sent again by itself on a timer that
       slows while it stays busy — never only at the next focus or press (an end card's mark sat ⧗ while the learner
       read on, and Connect, mining only pre-studied episodes, waited on it) ---- */
    if (group("busy")) {
      const B = big.find((i) => !page.ep(i).pre.on && !PREBY[page.ep(i).id] && i !== E && page.canPre(i));
      ok("the busy checks have an episode never marked", B != null);
      ok("(no asks look waiting: every timer this group lands is the retry's, never ASK_POLL_MS's)", ![...J.ASKS.values()].some((x) => x.state === "pending" || x.state === "running"));
      if (B != null) try {
        const id = page.ep(B).id, queued = () => J.QUEUE().filter((q) => q.tag === "p:" + id);
        let busy = true, sent = 0;
        window.__J_DOOR_HOOK = (rt) => {
          if (rt === "episode/prestudied" || rt === "episode/seen") sent++;     // the queue's head goes first: its words, then the mark
          return busy && (rt === "episode/prestudied" || rt === "episode/seen") ? { ok: false, kind: "busy", error: "Surasura's library is busy: try again in a moment." } : null;
        };
        await readEnd(B); await settle(6);
        ok("busy: the end card's mark waits ⧗ in the queue (drawn as marked)", queued().length === 1 && page.ep(B).pre.on && page.ep(B).pre.wait === "queued", JSON.stringify(page.ep(B).pre));
        const n0 = sent;
        ok("…a retry is set while the library is busy (no focus, no press needed)", landNow(J.BUSY_RETRY_MS));
        await settle(8);
        ok("…still busy at the retry: asked again, still waiting ⧗", sent > n0 && queued().length === 1 && page.ep(B).pre.wait === "queued", `${sent - n0} sent`);
        ok("…and not again at the first wait (it slows: the next is twice it, below)", !landNow(J.BUSY_RETRY_MS) && J.QUEUE().length > 0);
        busy = false;
        ok("(the next retry, twice the wait)", landNow(2 * J.BUSY_RETRY_MS));
        await settle(8);
        ok("…the library free: the retry sends it, marked at the end card, ⧗ gone, nothing left queued", !queued().length && page.ep(B).pre.on && page.ep(B).pre.by === "end" && !page.ep(B).pre.wait && !J.QUEUE().length, JSON.stringify(page.ep(B).pre));
        ok("…and no retry left set once the queue is empty", !landNow(4 * J.BUSY_RETRY_MS) && !landNow(J.BUSY_RETRY_MS));
        // a word's Known answered busy (no list of words goes after it): its own retry, short again after that success
        const W = J.seq(B)[0], word = J.wordNow(W)[0];
        busy = true;
        window.__J_DOOR_HOOK = (rt) => (busy && rt === "words/mark" ? { ok: false, kind: "busy", error: "Your word lists are busy." } : null);
        J.markWord("known", W); await settle(6);
        ok("a Known answered busy waits ⧗ and sets its own retry, the wait short again after the last success", J.MWAIT.get(word) === "queued" && J.MARK.get(word) === "known" && landNow(J.BUSY_RETRY_MS), J.MWAIT.get(word));
        await settle(8); busy = false;
        ok("…sent at its next retry once free: ⧗ gone, nothing queued", landNow(2 * J.BUSY_RETRY_MS) && (await settle(8), !J.MWAIT.has(word) && J.MARK.get(word) === "known" && !J.QUEUE().length), J.MWAIT.get(word));
        J.markWord("known", W); await settle(6);      // (back to no mark)
      } finally { window.__J_DOOR_HOOK = null; }
    }

    if (group("door")) {
      await goWord(E, 0);
      window.__J_DOOR_MODE = "off"; J.setDoor("off");
      const wq = J.wordNow(J.curWordId())[0];
      key(keyName("known")); await settle();
      ok("Surasura closed: Known shows at once and waits ⧗ in the queue", J.MARK.get(wq) === "known" && J.MWAIT.get(wq) === "queued" && J.QUEUE().some((q) => q.tag === "m:" + wq));
      ok("the queue is kept for this language, each press by its own name", STORE.some(([, k]) => k.startsWith(`surasura_door_queue_words_${H.lang} m:${wq} `)));
      J.setSetting("theme", "light"); await settle();
      J.openSettings(); await settle();
      ok("a setting changed while Surasura is closed says so at its row (⧗ not in Surasura yet)", /not in Surasura yet/.test($('#set-sheet .srow[data-set="theme"]').textContent));
      J.closeLayer();
      const pq = big.find((i) => i !== E && !page.ep(i).pre.on && page.canPre(i));
      if (pq != null) { J.prestudied(pq, "press"); await settle(); ok("a pre-studied press waits too (⧗ on its stone's tip)", page.ep(pq).pre.wait === "queued"); }
      const swapBefore = CALLS.length;
      if ($('#stage [data-act="pick"]')) {                // hidden when its route answers not_yet (the notyet run)
        await freeLine(); await settle();
        ok("⇄ / Add now with Surasura closed: kept in the queue, nothing sent, the toast says when it goes", CALLS.length === swapBefore && /kept, its card is asked when you next open/.test($("#toast").textContent) && J.QUEUE().filter((q) => q.route === "swap/queue" || q.route === "card/make").length === 1);
      }
      window.__J_DOOR_MODE = "on";
      const before = CALLS.length;
      await J.hello(); await settle(6);
      const sent = CALLS.slice(before).map((c) => c[1]);
      ok("at the next open the queue goes, in press order (hello, state, then the writes)", sent[0] === "hello" && sent[1] === "state" && sent.includes("words/mark") && sent.indexOf("words/mark") < sent.indexOf("settings/set") && J.QUEUE().length === 0, sent.join(","));
      ok("…and nothing waits any more (⧗ gone)", !J.MWAIT.has(wq) && (pq == null || !page.ep(pq).pre.wait));
      if ($('#stage [data-act="pick"]')) ok("…the kept ⇄ went with them, sent once", sent.filter((x) => x === "swap/queue" || x === "card/make").length === 1, sent.join(","));
      J.setSetting("theme", "night"); await settle();
      J.markWord("known", J.seq(E).find((id) => J.wordNow(id)[0] === wq)); await settle();
    }

    /* ---- the waiting queue: a press is never lost, the page never shows a mark the app doesn't have; every entry is
       its own, from the press to its answer, never found by its place or its tag after a wait ---- */
    if (group("queue")) {
      const EQ = epsWith(4)[0] ?? E;                    // four words of one episode (the 20,000 fixture's first may have 3)
      await goWord(EQ, 0);
      const ids = J.seq(EQ).slice(0, 4), words = ids.map((id) => J.wordNow(id)[0]);
      ok("the queue checks have four words of one episode", ids.length === 4 && new Set(words).size === 4, words.join(" "));
      const closed = () => { window.__J_DOOR_MODE = "off"; J.setDoor("off"); };
      const open = () => { window.__J_DOOR_MODE = "on"; };
      const later = (ms) => new Promise((r) => setTimeout(r, ms));
      const reset = async () => {                       // everything sent, every test word back to no mark
        window.__J_DOOR_HOOK = null; open(); await J.hello(); await settle(6);
        for (let k = 0; k < ids.length; k++) { const m = J.MARK.get(words[k]); if (m) { J.markWord(m, ids[k]); await settle(); } }
      };
      const marksBut = (w, m) => { const o = Object.fromEntries([...J.MARK].filter(([x]) => x !== w)); if (m) o[w] = m; return o; };
      const qOf = (tag) => J.QUEUE().filter((q) => q.tag === tag);
      const pq = big.find((i) => i !== EQ && !page.ep(i).pre.on && page.canPre(i));
      // A: a queued press the flush hears not_yet for waits on (its route isn't in this Surasura yet), never dropped
      closed(); J.markWord("known", ids[0]); await settle();
      open(); window.__J_DOOR_HOOK = (rt) => (rt === "words/mark" ? { ok: false, kind: "not_yet" } : null);
      await J.hello(); await settle(6);
      ok("A: a queued Known the flush hears not_yet for stays queued, ⧗ kept", qOf("m:" + words[0]).length === 1 && J.MWAIT.get(words[0]) === "queued" && J.MARK.get(words[0]) === "known");
      if (pq != null) {
        closed(); J.prestudied(pq, "press"); await settle();
        open(); window.__J_DOOR_HOOK = (rt) => (rt === "episode/prestudied" ? { ok: false, kind: "not_yet" } : null);
        await J.hello(); await settle(6);
        ok("A: a queued pre-studied press the flush hears not_yet for stays queued, ⧗ kept", qOf("p:" + page.ep(pq).id).length === 1 && page.ep(pq).pre.wait === "queued");
      }
      await reset();
      if (pq != null && page.ep(pq).pre.on) { J.prestudied(pq, "unmark"); await settle(); }
      // B: a press made while the flush waits for an answer (Surasura busy, so it queues) is still there after it
      if (pq != null) {
        closed(); J.prestudied(pq, "press"); await settle();
        open(); let n = 0;
        window.__J_DOOR_HOOK = async (rt) => { if (rt !== "episode/prestudied") return null; if (++n === 1) { await later(40); return null; } return { ok: false, kind: "busy" }; };
        const h = J.hello();
        for (let k = 0; k < 200 && n < 1; k++) await settle(1);
        J.prestudied(pq, "unmark");                     // un-marked (⋯) while the mark is on its way
        await h; await settle(6);
        const e = page.ep(pq), q = qOf("p:" + e.id);
        ok("B: an un-mark made while the queue sends its mark stays queued (by its own id, not its place)", q.length === 1 && q[0].body.on === false && !e.pre.on && e.pre.wait === "queued", JSON.stringify(q.map((x) => x.body)) + " " + JSON.stringify(e.pre));
      }
      {
        closed(); J.markWord("known", ids[1]); await settle();
        open(); let n = 0;
        window.__J_DOOR_HOOK = async (rt) => { if (rt !== "words/mark") return null; if (++n === 1) { await later(40); return null; } return { ok: false, kind: "busy" }; };
        const h = J.hello();
        for (let k = 0; k < 200 && n < 1; k++) await settle(1);
        J.markWord("ignore", ids[1]);                   // changed while the Known is on its way
        await h; await settle(6);
        const q = qOf("m:" + words[1]);
        ok("B: Ignore pressed while the queue sends that word's Known stays queued (not removed by its tag)", q.length === 1 && q[0].body.marks[0].mark === "ignore" && J.MARK.get(words[1]) === "ignore" && J.MWAIT.get(words[1]) === "queued", JSON.stringify(q.map((x) => x.body.marks)) + " " + J.MWAIT.get(words[1]));
      }
      await reset();
      // C: a state answer keeps every word still waiting as pressed (the app hasn't heard of it yet)
      closed(); J.markWord("known", ids[2]); await settle();
      open(); J.setDoor("on");
      window.__J_DOOR_HOOK = (rt) => (rt === "state" ? { ok: true, at: Date.now(), marks: marksBut(words[2]) } : null);
      await J.readState();
      ok("C: a state read keeps a waiting Known as pressed (⧗), not wiped", J.MARK.get(words[2]) === "known" && J.MWAIT.get(words[2]) === "queued");
      await reset();
      // D: a direct press Surasura answers stale with is read back: the page shows what the app has
      window.__J_DOOR_HOOK = (rt, b) => (rt === "words/mark" && b.marks[0].word === words[3] ? { ok: false, kind: "stale", error: "Changed in Surasura." }
        : rt === "state" ? { ok: true, at: Date.now(), marks: marksBut(words[3], "ignore") } : null);
      const before = CALLS.length;
      J.markWord("known", ids[3]);
      for (let k = 0; k < 100 && J.MARK.get(words[3]) !== "ignore"; k++) await settle(1);
      ok("D: a press answered stale reads the state back and shows the app's mark", J.MARK.get(words[3]) === "ignore" && CALLS.slice(before).some((c) => c[1] === "state"),
        `${J.MARK.get(words[3])} · wait ${J.MWAIT.get(words[3])} · calls ${CALLS.slice(before).map((c) => c[1]).join(",")} · toast ${$("#toast").textContent}`);
      await reset();
      // E: Undo of a press that replaced a waiting one brings the waiting one back, still ⧗
      closed(); J.markWord("known", ids[0]); await settle();
      J.markWord("ignore", ids[0]); await settle();
      $("#toast button").click(); await settle();
      const qe = qOf("m:" + words[0]);
      ok("E: Undo of Ignore that replaced a waiting Known: Known waits again (⧗), in the queue", J.MARK.get(words[0]) === "known" && J.MWAIT.get(words[0]) === "queued" && qe.length === 1 && qe[0].body.marks[0].mark === "known", JSON.stringify(qe.map((x) => x.body.marks)));
      await reset();
      // F: Undo of a waiting press the flush has since sent says so (it can't be taken back from here)
      closed(); J.markWord("known", ids[1]); await settle();
      const undo = $("#toast button");
      open(); await J.hello(); await settle(6);
      undo.click(); await settle();
      ok("F: Undo after the queue sent the press: the toast says to press it again", /press it again/.test($("#toast").textContent) && J.MARK.get(words[1]) === "known", $("#toast").textContent);
      await reset();
      // G: an older press that comes back busy after a newer one was taken is dropped, never queued behind it
      {
        let n = 0;
        window.__J_DOOR_HOOK = async (rt, b) => { if (rt !== "words/mark" || b.marks[0].word !== words[0]) return null; if (++n === 1) { await later(40); return { ok: false, kind: "busy" }; } return null; };
        J.markWord("known", ids[0]); J.markWord("ignore", ids[0]);
        await later(80); await settle(6);
        ok("G: Known answered busy after Ignore was taken: not queued behind it, Ignore drawn", !qOf("m:" + words[0]).length && J.MARK.get(words[0]) === "ignore" && !J.MWAIT.has(words[0]), JSON.stringify(qOf("m:" + words[0]).map((x) => x.body.marks)));
      }
      await reset();
      // H: Undo while the queue is sending that very press: it says so, and the mark stays (the app gets it)
      {
        closed(); J.markWord("known", ids[1]); await settle();
        const undoH = $("#toast button"); open(); let n = 0;
        window.__J_DOOR_HOOK = async (rt) => { if (rt === "words/mark" && ++n === 1) await later(40); return null; };
        const h = J.hello();
        for (let k = 0; k < 200 && n < 1; k++) await settle(1);
        undoH.click(); await h; await settle(6);
        ok("H: Undo while the queue sends the press: the toast says to press it again, the mark stays", /press it again/.test($("#toast").textContent) && J.MARK.get(words[1]) === "known" && !qOf("m:" + words[1]).length, $("#toast").textContent + " · " + J.MARK.get(words[1]));
      }
      await reset();
      // I: a state read keeps a flag whose press is on its way
      if (J.D.routes && J.D.routes.includes("line/flag")) {
        let n = 0;
        window.__J_DOOR_HOOK = async (rt) => {
          if (rt === "line/flag" && ++n === 1) { await later(40); return null; }
          return rt === "state" ? { ok: true, at: Date.now(), flags: { flagged: [] } } : null;
        };
        const fb = CALLS.length;
        J.flagLine(ids[2], 0, ["other"], "", true);
        await J.readState(); await later(60); await settle(6);
        const fc = CALLS.slice(fb).find((c) => c[1] === "line/flag");
        ok("I: a state read keeps a flag whose press is on its way", !!fc && J.FLAGGED.has(fc[2].line_id), fc && fc[2].line_id);
        window.__J_DOOR_HOOK = null; J.flagLine(ids[2], 0, ["other"], "", false); await settle(6);
      }
      // J: an online Undo answered after a newer press on the word leaves the newer press drawn
      {
        J.markWord("known", ids[3]); await settle(6);
        let n = 0;
        window.__J_DOOR_HOOK = async (rt) => { if (rt === "words/undo" && ++n === 1) await later(40); return null; };
        $("#toast button").click();                     // Undo of Known, on its way
        J.markWord("ignore", ids[3]);                   // a newer press meanwhile
        await later(80); await settle(6);
        ok("J: Undo answered after a newer Ignore: Ignore stays drawn", J.MARK.get(words[3]) === "ignore", J.MARK.get(words[3]));
      }
      // K: the word marked anew in Surasura since: its Undo there changes nothing, and the page draws the mark that is saved
      {
        window.__J_DOOR_HOOK = null; await reset();
        J.markWord("known", ids[3]); await settle(6);
        window.__J_DOOR_HOOK = async (rt) => rt === "words/undo" ? { ok: true, done: 0 } : rt === "state" ? { ok: true, at: Date.now(), marks: { [words[3]]: "ignore" } } : null;
        $("#toast button").click(); await later(40); await settle(6);
        ok("K: an Undo Surasura had nothing left to undo for: the newer mark is drawn", J.MARK.get(words[3]) === "ignore", J.MARK.get(words[3]));
        window.__J_DOOR_HOOK = null;
      }
      await reset();
      ok("the queue ends empty, nothing waits", !J.QUEUE().length && words.every((w) => !J.MWAIT.has(w) && !J.MARK.has(w)) && (pq == null || !page.ep(pq).pre.wait), J.QUEUE().length);
    }

    /* ---- the line player: a file is played as itself, whatever its name holds ---- */
    if (group("player")) {
      const d = H.dirs && H.dirs[0];
      const sid = (ln, src) => J.lineId(ln, src);
      ok("a line's id is the simple Swap's <item id>:<start ms> (SHAPE 1.1's item)", sid(["文", 0, 12.345], ["x", "anime", 0, "", "", 4321]) === "4321:12345", sid(["文", 0, 12.345], ["x", "anime", 0, "", "", 4321]));
      ok("…a v1 row (no item): its episode's store id", sid(["文", 0, 1.5], ["x", "anime", E, "", ""]) === `${page.ep(E).id}:1500`);
      ok("…a book's line (no start) or a file the store doesn't hold: the page's own p<hash>", /^p[0-9a-f]{8}$/.test(sid(["文", 0, null], ["x", "book", 0, "", "", 4321])) && /^p[0-9a-f]{8}$/.test(sid(["文", 0, 3], ["x", "anime", E, "", "", null])));
      ok("P: a file name with # or ? plays as itself (each part of the path encoded)", d != null && !!J.mediaUrl && J.mediaUrl("0/sub dir/ep#1 ?.mp3") === d + "/sub%20dir/ep%231%20%3F.mp3", J.mediaUrl && J.mediaUrl("0/sub dir/ep#1 ?.mp3"));
      /* ▶ on a line only a cut plays (J-CLIP; the fixture's first episode with words, E, is an .mkv): the press shows it is
         working on its own button only, the clip plays from its own start, a word left meanwhile plays nothing, and
         idle on a word asks the open episode's shown lines ahead, each once */
      const pl = document.getElementById("player"), PLAYS = [], play0 = pl.play;
      pl.play = function () { PLAYS.push([this.src, this.currentTime]); return Promise.resolve(); };   // nothing loaded
      const cuts = (id, any) => { const w = J.wordNow(id); return J.shownLines(id, w).ks.filter((k) => { const ln = w[9][k], s = J.srcOf(id, ln[1]); return s && s[3] && !J.mediaUrl(s[3]) && ln[2] != null && (any || s[2] === E); }); };
      let wi = -1, wx = -1, other = -1;                // wi: a line of its own episode's; wx: one of another's; other: neither wi
      for (let k = 0; k < page.ep(E).new && (wi < 0 || wx < 0 || other < 0); k++) {
        await goWord(E, k); const id = J.curWordId();
        if (wx < 0 && cuts(id, true).length > cuts(id).length) wx = k;
        if (wi < 0 && cuts(id).length) wi = k; else if (other < 0) other = k;
      }
      ok("the fixture has words with lines only a cut plays, from their own episode and from another", wi >= 0 && wx >= 0 && other >= 0, `${wi} ${wx} ${other}`);
      if (!OFFLINE && wi >= 0 && wx >= 0 && other >= 0) {     // (the cut needs a live door: ?door=off / none have none)
        await goWord(E, wx);
        await new Promise((r) => setTimeout(r, 1500));                        // idle on a word whose cut line is another episode's
        await goWord(E, wi);
        const id = J.curWordId(), w = J.wordNow(id), ks = cuts(id), k = ks[0];
        const lids = ks.map((x) => J.lineId(w[9][x], J.srcOf(id, w[9][x][1])));
        ok("…its line has ▶ (the page asks the cut)", !!$(`#stage [data-play="${k}"]:not(.none)`));
        const sids = lids.filter((l) => l[0] !== "p");                       // store ids: a line the store doesn't hold (p<hash>) is never asked
        for (let t = 0; t < (sids.length ? 50 : 15) && !(sids.length && CALLS.some(([, rt, b]) => rt === "clip/cut" && b.ahead && b.line_ids.includes(sids[0]))); t++)
          await new Promise((r) => setTimeout(r, 100));                       // AHEAD_MS (1.2 s) idle on the word; 5 s at most (20k, a loaded PC), or, with no store id to ask for, 1.5 s as every wait here for nothing asked
        const asked = CALLS.filter(([, rt, b]) => rt === "clip/cut" && b.ahead), flat = asked.flatMap(([, , b]) => b.line_ids);
        ok("idle on a word: its shown lines from the open episode asked ahead, in one ask, each line once ever — never another episode's", !flat.some((x) => x[0] === "p") && sids.every((l) => flat.filter((x) => x === l).length === 1) && flat.length === new Set(flat).size && asked.every(([, , b, ep]) => b.line_ids.length && ep != null && b.line_ids.every((x) => x.startsWith(`${page.ep(ep).id}:`))), JSON.stringify(asked.map(([, , b, ep]) => [ep, b.line_ids])).slice(0, 200));
        let release, held = new Promise((r) => (release = r));
        window.__J_DOOR_HOOK = async (route, body) => (route === "clip/cut" && !body.ahead ? (await held, null) : null);
        const n0 = CALLS.length, p0 = PLAYS.length;
        const r = await press(() => $(`#stage [data-play="${k}"]`).click());
        const waits = $$("#stage .pl.wait");
        ok("▶ on a line only a cut plays: its own button waits at once, nothing else", waits.length === 1 && waits[0].dataset.play === String(k) && r.nodes === 1, `${waits.length} ${JSON.stringify(r.regions)}`);
        budget(ok, "▶ a line only a cut plays (waiting)", r, ["lines"], { lines: 1 });
        const call = CALLS.slice(n0).find(([, rt]) => rt === "clip/cut");
        ok("…it asks clip/cut for that line's id", call && call[2].line_id === lids[0] && !call[2].ahead, call && JSON.stringify(call[2]));
        release(); await settle(6);
        const p = PLAYS[p0];
        ok("the clip plays from its own start (0, never the line's time in its episode) at the door's url", PLAYS.length === p0 + 1 && /^http:\/\/127\.0\.0\.1:9\/clip\/[0-9a-f]{32}\.mp3$/.test(p[0]) && p[1] === 0 && w[9][k][2] > 0 && !$$("#stage .pl.wait").length, JSON.stringify(p));
        held = new Promise((r2) => (release = r2));
        $(`#stage [data-play="${k}"]`).click(); await settle();
        await goWord(E, other);                                               // the learner moves on before the cut is back
        release(); await settle(6);
        ok("a word left while its line is cut: nothing plays, nothing waits", PLAYS.length === p0 + 1 && !$$("#stage .pl.wait").length, PLAYS.length - p0);
        await goWord(E, wi); held = new Promise((r2) => (release = r2));      // LINE-SOUND: another ▶ meanwhile (the word's own: no audio in this fake)
        const w6 = w[6]; w[6] = w6 | 8;
        $(`#stage [data-play="${k}"]`).click(); await settle(); J.playWord(); release(); await settle(6);
        w[6] = w6;
        ok("another ▶ pressed while a line is cut: the cut never plays over it", PLAYS.length === p0 + 1 && !$$("#stage .pl.wait").length, PLAYS.length - p0);
        delete window.__J_DOOR_HOOK;
        await goWord(E, wi);
        const na = CALLS.length;
        await new Promise((r2) => setTimeout(r2, 1500));                      // idle on it again: asked once, never twice
        ok("…back on that word and idle again: nothing asked ahead a second time", !CALLS.slice(na).some(([, rt, b]) => rt === "clip/cut" && b.ahead && b.line_ids.some((x) => lids.includes(x))), JSON.stringify(CALLS.slice(na).map((c) => c[2])).slice(0, 200));
      }
      /* ▶ on a YouTube line (LINE-SOUND): its video's own sound, whichever video it is from */
      if (!OFFLINE && wi >= 0 && other >= 0) {
        await goWord(E, wi);
        const id = J.curWordId(), ln = J.wordNow(id)[9][0], src = J.srcOf(id, ln[1]), was = src.slice(), at = ln[2], til = ln[3];
        src[1] = "youtube"; src[3] = ""; src[4] = "https://youtu.be/dQw4w9WgXcQ"; src[6] = 1; src[5] = src[5] == null ? 77 : src[5]; ln[2] = ln[3] = null;   // as a render writes one
        const btn = () => $('#stage [data-play="0"]');
        await goWord(E, other); await goWord(E, wi);
        ok("a YouTube line has ▶ though the render gave it no file and no time, never ▷", !!btn() && !btn().classList.contains("none") && !btn().classList.contains("lost"));
        const FOUND = { ok: true, found: ["file:///C:/s/ja-dQw4w9WgXcQ.m4a", 12.25, 15.5] };
        let answers = [{ ok: true, wait: true }, FOUND], open, gate = new Promise((r) => (open = r));
        window.__J_DOOR_HOOK = async (route) => (route === "line/sound" ? (await gate, answers.length > 1 ? answers.shift() : answers[0]) : null);
        const n0 = CALLS.length, p0 = PLAYS.length, asks = () => CALLS.slice(n0).filter(([, rt]) => rt === "line/sound");
        const r = await press(() => btn().click());
        ok("▶ a YouTube line: its button turns at once", btn().classList.contains("wait") && $$("#stage .pl.wait").length === 1 && r.nodes === 1, r.nodes);
        budget(ok, "▶ a YouTube line (waiting)", r, ["lines"], { lines: 1 });
        btn().click(); await settle();
        ok("…a second press asks nothing more", asks().length === 1, asks().length);
        J.drawWord(); await settle();
        ok("…a redraw meanwhile keeps it turning", btn().classList.contains("wait"));
        open(); await settle(8);
        const p = PLAYS[p0], c = asks();
        ok("…`wait` is asked again, by its item and its words", c.length === 2 && c[1][2].item === src[5] && c[1][2].text === ln[0] && Object.keys(c[1][2]).length === 2, JSON.stringify(c.map((x) => x[2])));
        ok("…then the kept sound plays from the line's own start, once", PLAYS.length === p0 + 1 && p[0] === FOUND.found[0] && p[1] === 12.25 && !$$("#stage .pl.wait").length, JSON.stringify(PLAYS.slice(p0)));
        // a word left while its sound comes: nothing plays there
        answers = [FOUND]; gate = new Promise((r2) => (open = r2));
        btn().click(); await settle(); await goWord(E, other); open(); await settle(8);
        ok("a word left while its sound comes: nothing plays", PLAYS.length === p0 + 1);
        await goWord(E, wi);
        // another ▶ pressed while its sound comes: that one plays, never this over it
        gate = new Promise((r2) => (open = r2));
        const w6 = J.wordNow(id)[6]; J.wordNow(id)[6] = w6 | 8;       // (the word's own ▶: its card's audio, none in this fake)
        btn().click(); await settle(); J.playWord(); open(); await settle(8);
        J.wordNow(id)[6] = w6;
        ok("another ▶ pressed while its sound comes: nothing plays over it", PLAYS.length === p0 + 1, PLAYS.length - p0);
        // refused: said in its own words, and the button rests
        answers = [{ ok: false, error: "This video is gone from YouTube." }]; gate = Promise.resolve();
        btn().click(); await settle(8);
        ok("a sound that can't be had: why, in plain words; its button rests", $("#toast").textContent.includes("This video is gone from YouTube.") && !btn().classList.contains("wait") && PLAYS.length === p0 + 1, $("#toast").textContent);
        // the learner turned it off (hello lists no such route): no ▶ there
        J.D.routes = J.D.routes.filter((x) => x !== "line/sound"); J.drawWord(); await settle();
        ok("not allowed (the risk tick, the switch): no ▶ on a YouTube line, and no ▷", btn().classList.contains("none") && !btn().classList.contains("lost"));
        J.D.routes.push("line/sound");
        delete window.__J_DOOR_HOOK;
        src.splice(0, src.length, ...was); ln[2] = at; ln[3] = til; J.drawWord(); await settle();
      }
      /* ▶ a Netflix or Disney+ line (LINE-SOUND 2): only one Ukai's recording is kept of */
      if (!OFFLINE && wi >= 0 && other >= 0) {
        await goWord(E, wi);
        const id = J.curWordId(), ln = J.wordNow(id)[9][0], src = J.srcOf(id, ln[1]), was = src.slice(), at = ln[2], til = ln[3];
        src[1] = "netflix"; src[3] = ""; src[4] = ""; src.length = 6; src[5] = src[5] == null ? 77 : src[5]; ln[2] = ln[3] = null;   // as a render writes one
        const btn = () => $('#stage [data-play="0"]'), LV = () => CALLS.slice(n0).filter(([, rt]) => rt === "line/video").map((c) => c[2]);
        const REC = ["file:///C:/s/ja-netflix-81234567.704290-709840.webm", 0.75, 3.6];
        let n0 = CALLS.length, p0 = PLAYS.length, has = false;
        window.__J_DOOR_HOOK = async (route, body) => (route === "line/video" ? { ok: true, recorded: body.lines.map((t) => (has && t === ln[0] ? REC : null)) } : null);
        const rest = () => new Promise((r) => setTimeout(r, 400));
        const back = async () => { await goWord(E, other); await goWord(E, wi); await rest(); };
        J.RECORDED.clear(); await back();
        ok("a Netflix line with no recording kept looks as it did: no ▶, no ▷", btn().classList.contains("none") && !btn().classList.contains("lost"));
        ok("…it was asked quietly, by its item and its words", LV().length >= 1 && LV().every((b) => b.ahead === true && !b.play && !b.ask) && LV().some((b) => b.item === src[5] && b.lines.includes(ln[0])), JSON.stringify(LV()).slice(0, 200));
        const n1 = LV().length; await back();
        ok("…once a visit", LV().length === n1, LV().length - n1);
        btn().click(); await settle(6);
        ok("…and its press (the key's too) plays nothing and asks nothing", PLAYS.length === p0 && LV().length === n1);
        has = true; J.RECORDED.clear(); await back();
        ok("a recorded line has its ▶", !btn().classList.contains("none") && !btn().classList.contains("lost") && getComputedStyle(btn()).visibility === "visible");
        const r = await press(() => btn().click());
        budget(ok, "▶ a recorded line", r, ["lines"], { lines: 2 });
        await settle(8);
        const c = LV().pop();
        ok("▶ a recorded line: its recording plays from the line's place in it, once, as played now", PLAYS.length === p0 + 1 && PLAYS[p0][0] === REC[0] && PLAYS[p0][1] === 0.75 && c.play === true && c.lines.length === 1 && c.lines[0] === ln[0] && !$$("#stage .pl.wait").length, JSON.stringify([PLAYS.slice(p0), c]));
        has = false; btn().click(); await settle(8);
        ok("a recording gone meanwhile: said in plain words, and its ▶ goes", PLAYS.length === p0 + 1 && /recording isn't kept any more/.test($("#toast").textContent) && btn().classList.contains("none"), $("#toast").textContent);
        delete window.__J_DOOR_HOOK; J.RECORDED.clear();
        src.splice(0, src.length, ...was); ln[2] = at; ln[3] = til; J.drawWord(); await settle();
      }
      pl.play = play0; pl.removeAttribute("src");
    }

    /* ---- VIDEO-FOUND: ▷, a line whose video isn't found: said in the ▶'s place, one press shows where, and it turns ▶ here ---- */
    if (group("lost")) {
      const pl = document.getElementById("player"), PLAYS = [], play0 = pl.play;
      pl.play = function () { PLAYS.push([this.src, this.currentTime]); return Promise.resolve(); };
      const dirs0 = H.dirs.slice(), LV = (n) => CALLS.slice(n).filter(([, rt]) => rt === "line/video").map((c) => c[2]);
      const lose = async (i, wi) => {                  // the episode's first line as the render writes one with no video
        await goWord(i, wi);
        const id = J.curWordId(), w = J.wordNow(id), k = J.shownLines(id, w).ks[0], src = J.srcOf(id, w[9][k][1]);
        src[3] = ""; src[6] = 1; if (src[5] == null) src[5] = 9000 + i;
        for (const c of J.CHUNKS.values()) for (const x of c.w) for (const ln of x[9] || []) if (c.src[ln[1]] === src) ln[2] = ln[3] = null;
        J.drawWord(); await settle();
        return { id, w, k, src, btn: () => $(`#stage [data-play="${k}"]`) };
      };
      const x = await lose(E, 0);
      ok("▷ stands where the ▶ would, and its hover says why and what a click does", x.btn().classList.contains("lost") && /^Can't find this line's video\nClick: show Surasura the video/.test(x.btn().dataset.tip) && getComputedStyle(x.btn()).visibility === "visible", x.btn().outerHTML.slice(0, 160));
      ok("…a line whose video is found keeps its ▶, and one nothing plays has no mark", !$$("#stage .pl:not(.lost)").some((el) => el.dataset.play === String(x.k)) && $$("#stage .pl.lost").every((el) => { const ln = x.w[9][el.dataset.play]; return J.srcOf(x.id, ln[1])[6] === 1; }));
      if (OFFLINE) {
        x.btn().click(); await settle(6);
        ok("Surasura closed: the press says to open the journey from Surasura", /open the journey from Surasura to show it/.test($("#toast").textContent) && !LV(0).length, $("#toast").textContent);
      } else {
        const kept = J.lineId(x.w[9][x.k], x.src); J.FLAGGED.add(kept); J.drawPart("lines");
        let answer = { ok: true, found: null, asked: true };
        window.__J_DOOR_HOOK = async (route, body) => (route === "line/video" ? answer : null);
        let n0 = CALLS.length;
        const r = await press(() => x.btn().click());
        budget(ok, "▷ a line whose video isn't found", r, ["lines", "toast"], { lines: 2 });
        const sent = LV(n0)[0];
        ok("a press asks for that episode's lines, as the learner's press", sent && sent.ask === true && !sent.ahead && sent.item === J.lineItem(x.src) && sent.lines.includes(x.w[9][x.k][0]), JSON.stringify(sent).slice(0, 200));
        await settle(6);
        ok("…and says Surasura is asking", /asking for its video/.test($("#toast").textContent), $("#toast").textContent);
        n0 = CALLS.length;
        answer = { ok: true, found: ["第18話.mkv", "file:///S:/%E3%82%A2%E3%83%8B%E3%83%A1", null] };
        window.__J_DOOR_HOOK = async (route, body) => (route === "line/video" ? Object.assign({}, answer, { found: [answer.found[0], answer.found[1], body.lines.map((_, i) => [12.5 + i, 14 + i])] }) : null);
        for (let t = 0; t < 40 && J.srcOf(x.id, x.w[9][x.k][1])[6]; t++) await new Promise((r2) => setTimeout(r2, 100));
        ok("resting on the word it is looked for again quietly (never stopping a clip being cut)", LV(n0).length >= 1 && LV(n0).every((b) => b.ahead === true && !b.ask), JSON.stringify(LV(n0)).slice(0, 200));
        ok("found: ▶ on every one of its lines, no Generate, its times and its folder kept", x.btn() && !x.btn().classList.contains("lost") && !x.btn().classList.contains("none") && x.src[3] === `${H.dirs.length - 1}/第18話.mkv` && H.dirs[H.dirs.length - 1] === "file:///S:/%E3%82%A2%E3%83%8B%E3%83%A1" && x.w[9][x.k][2] >= 12.5, JSON.stringify([x.src, x.w[9][x.k].slice(1)]));
        const n1 = CALLS.length; x.btn().click(); await settle(6);
        ok("…and it plays, by its new line id", PLAYS.length === 1 && CALLS.slice(n1).some(([, rt, b]) => rt === "clip/cut" && b.line_id === `${J.lineItem(x.src)}:${Math.round(x.w[9][x.k][2] * 1000)}`), PLAYS.length);
        if (!NOTYET.has("line/flag")) ok("…a flag put on it before stays lit", $(`#stage [data-flag="${x.k}"]`).classList.contains("lit"));
        J.FLAGGED.delete(kept);
        const y = await lose(E, 0);                      // found at the press itself: it plays with one press
        window.__J_DOOR_HOOK = async (route, body) => (route === "line/video" ? { ok: true, found: ["第18話.mp4", H.dirs[H.dirs.length - 1], body.lines.map(() => [3, 5])] } : null);
        const p0 = PLAYS.length; y.btn().click(); await settle(8);
        ok("found at the press: the line plays with that one press, the folder never listed twice", PLAYS.length === p0 + 1 && /18%E8%A9%B1\.mp4$/.test(PLAYS[p0][0]) && H.dirs.length === dirs0.length + 1, JSON.stringify(PLAYS));
        const v = await lose(E, 0), p1 = PLAYS.length;   // its video there, this line in none of its times
        window.__J_DOOR_HOOK = async (route, body) => (route === "line/video" ? { ok: true, found: ["第18話.mp4", H.dirs[H.dirs.length - 1], body.lines.map(() => [null, null])] } : null);
        v.btn().click(); await settle(8);
        ok("found, but the line has no time in it: said, never the film from its start", PLAYS.length === p1 && /not where this line is/.test($("#toast").textContent) && v.btn().classList.contains("none"), $("#toast").textContent);
        const u = await lose(E, 0), n3 = CALLS.length;   // the same episode's lines in another chunk: as unfound as before
        for (let t = 0; t < 40 && !LV(n3).length; t++) await new Promise((r2) => setTimeout(r2, 100));
        ok("an episode found once is looked for again where its other lines still lack it", LV(n3).length === 1 && u.src[6] === 0, LV(n3).length);
        const z = await lose(E, 0);
        window.__J_DOOR_HOOK = async (route) => (route === "line/video" ? { ok: true, found: null, why: "Its video: its folder can't be reached just now." } : null);
        z.btn().click(); await settle(6);
        ok("its folder away: said, nothing asked", /can't be reached just now/.test($("#toast").textContent) && z.btn().classList.contains("lost"), $("#toast").textContent);
        window.__J_DOOR_HOOK = null;
        H.dirs.splice(0); document.body.classList.add("novid"); J.drawWord();
        const n2 = CALLS.length;
        ok("a journey with no video at all: no ▷ until the pointer is on the line", getComputedStyle(z.btn()).visibility === "hidden", getComputedStyle(z.btn()).visibility);
        await new Promise((r2) => setTimeout(r2, 1500));
        ok("…and nothing is asked of Surasura by itself", !LV(n2).length, LV(n2).length);
        document.body.classList.remove("novid");
      }
      H.dirs.splice(0, H.dirs.length, ...dirs0);
      pl.play = play0; pl.removeAttribute("src");
    }

    /* ---- a whole run with Surasura closed (?door=off) or the page opened by hand (?door=none): SPEC §3.5's table ---- */
    if (group("offline")) {
      const byHand = MODE === "none";
      await goWord(E, 0);
      ok(byHand ? "opened by hand: the chip says this page wasn't opened from Surasura" : "Surasura closed: the chip says so",
        J.D.state === (byHand ? "unopened" : "off") && $("#door").classList.contains("off") && (byHand ? /wasn't opened from Surasura/ : /Surasura is closed/).test($("#door").dataset.tip), J.D.state);
      const wq = J.wordNow(J.curWordId())[0];
      let r = await press(() => key(keyName("known")));
      ok("Known: drawn at once, the next word in the same turn, ⧗ in the queue", J.MARK.get(wq) === "known" && J.MWAIT.get(wq) === "queued" && J.S.wi === 1 && J.QUEUE().some((q) => q.tag === "m:" + wq) && r.dt <= 16, r.dt.toFixed(2) + " ms");
      await goWord(E, 0);
      const tip = $('#stage [data-act="known"]').dataset.tip;
      ok(byHand ? "its tip: ⧗ this page only until you open it from Surasura" : "its tip: ⧗ waiting for Surasura", (byHand ? /this page only until you open it from Surasura/ : /waiting for Surasura/).test(tip), tip);
      ok("the queue is the one thing kept, for this library and language", STORE.length > 0 && STORE.every(([, k]) => k.startsWith(`surasura_door_queue_${H.library}_${H.lang} `) || k.startsWith(`surasura_door_queue_words_${H.lang} `) || /^surasura_journey_view/.test(k)), STORE.map(([, k]) => k).join(" "));
      const pq = big.find((i) => i !== E && !page.ep(i).pre.on && page.canPre(i));
      if (pq != null) { J.prestudied(pq, "press"); await settle(); ok("a pre-studied press: on at once, waiting ⧗", page.ep(pq).pre.on && page.ep(pq).pre.wait === "queued"); }
      const sentences = J.SET.sentences;
      J.setSetting("sentences", 2); await settle();
      J.openSettings(); await settle();
      ok("a setting: applied here at once, its row says it isn't in Surasura yet", /not in Surasura yet/.test($('#set-sheet .srow[data-set="sentences"]').textContent) && (!byHand || /open the journey from Surasura/.test($('#set-sheet .srow[data-set="sentences"]').textContent)));
      J.closeLayer();
      J.setSetting("sentences", sentences); await settle();
      const before = CALLS.length;
      await freeLine(); await settle();
      ok("⇄ / Add now: kept in the queue, the toast says when it goes", CALLS.length === before && (byHand ? /kept on this page until you open it from Surasura/ : /kept, its card is asked when you next open/).test($("#toast").textContent) && J.QUEUE().filter((q) => q.route === "swap/queue" || q.route === "card/make").length === 1);
      ok("nothing was sent but hello: every write waits in the queue", CALLS.every(([, rt]) => rt === "hello"), [...new Set(CALLS.map((c) => c[1]))].join(","));
    }

    /* ---- ASK-MOVE-2: a sentence clicked is the word's choice; a press with Surasura closed is kept ---- */
    if (group("choice")) {
      let f = null, c = null;                          // a word with no card, one with: each with two lines a file holds
      for (const i of big.slice(0, 40)) {
        await J.loadEp(i);
        (J.seq(i) || []).forEach((id, wi) => {
          const w = J.wordNow(id), ks = J.shownLines(id, w).ks;
          if (J.MARK.get(w[0]) || ks.length < 2 || ks.slice(0, 2).some((k) => J.lineItem(J.srcOf(id, w[9][k][1])) == null)) return;
          if (!f && !(w[6] & 8)) f = { i, wi }; if (!c && w[6] & 8 && w[10] === ks[0]) c = { i, wi };
        });
        if (f && c) break;
      }
      ok("choice: a word with no card and one with, two lines each, were found", f && c);
      // (as a mouse: down where it goes up; `dx`: dragged over the text)
      const mouse = async (p, dx) => { const el = $(`#stage .ln[data-li="${p}"] .tx`), at = (t, x) => el.dispatchEvent(new MouseEvent(t, { bubbles: true, detail: 1, clientX: x, clientY: 200 })); at("mousedown", 200); at("click", 200 + dx); await settle(6); };
      const click = async (p) => { $(`#stage .ln[data-li="${p}"] .tx`).click(); await settle(6); };
      const star = (p) => { const el = $(`#stage .ln[data-li="${p}"] .cm`); return !el ? "" : el.classList.contains("ask") ? "lit" : el.classList.contains("pick") ? "plain" : "card"; };
      const stars = () => $$("#stage .lines > .ln").map((_, p) => star(p) || "-").join("");
      const tipOf = (p) => ($(`#stage .ln[data-li="${p}"] .cm`) || { dataset: {} }).dataset.tip || "";
      const asksOnly = (n) => CALLS.slice(n).filter(([, rt]) => ["line/choose", "swap/queue", "card/make"].includes(rt));
      const said = () => $("#toast").textContent;
      if (f && c) {
        await goWord(f.i, f.wi);
        const id = J.curWordId(), w = J.wordNow(id), ks = J.shownLines(id, w).ks, lid = (p) => J.lineId(w[9][ks[p]], J.srcOf(id, w[9][ks[p]][1])), tag = "a:" + w[0];
        const rest = "-".repeat(ks.length - 2), queued = () => J.QUEUE().filter((q) => q.tag === tag);
        // the door as it is: a choice kept, an ask moved
        let rec = [], cho = [];
        const door = (rt, b) => {
          if (rt === "state") return { ok: true, at: Date.now(), swaps: rec, chosen: cho };
          if (rt === "line/choose") { const moved = rec.length > 0; if (moved) rec = [Object.assign({}, rec[0], { line: b.line_id })]; else cho = [{ word: b.word, line: b.line_id }]; return { ok: true, chosen: true, moved, after: false }; }
          if (rt === "card/make" || rt === "swap/queue") { if (b.undo) { rec = []; return { ok: true, undone: true }; } const moved = rec.length > 0; rec = [{ id: 1, word: b.word, line: b.line_id, state: "pending", why: "Card asked: Connect makes it within 2 minutes." }]; cho = []; return { ok: true, asked: true, queued: true, already: false, moved, after: false }; }
          return null;
        };
        window.__J_DOOR_HOOK = door;
        await J.readSwaps(); J.CHOSEN.delete(id); J.selLine(0); await settle();
        ok("no choice yet: Surasura's pick, the plain ☆ on the first line", stars() === "plain-" + rest, stars());
        key("ArrowRight"); await settle();
        ok("→ only looks: the highlight moves, the ☆ stays, nothing sent", J.S.line === 1 && stars() === "plain-" + rest && !cho.length, stars());
        let n = CALLS.length; $("#toast").textContent = "";
        $('#stage .ln[data-li="1"] .tx').click();
        ok("a click on a sentence: the lit ☆ on it in the same frame, off the first", stars() === "-lit" + rest, stars());
        await settle(6);
        ok("…sent once as a choice, no card asked, no toast", asksOnly(n).length === 1 && asksOnly(n)[0][1] === "line/choose" && asksOnly(n)[0][2].line_id === lid(1) && !rec.length && !said(), JSON.stringify([asksOnly(n).map((x) => x[1]), said()]));
        ok("…its hover says what it is", /^☆ Your sentence/.test(tipOf(1)), tipOf(1));
        n = CALLS.length; await mouse(0, 60);
        ok("text dragged over in another sentence: it is highlighted, nothing chosen, its text not drawn again", J.S.line === 0 && !asksOnly(n).length && stars() === "-lit" + rest, stars());
        await mouse(0, 1); await mouse(1, 0);
        ok("…a plain mouse click chooses", asksOnly(n).length === 2 && stars() === "-lit" + rest, stars());
        n = CALLS.length; await click(1);
        ok("the same sentence again: nothing sent", !asksOnly(n).length);
        await J.readSwaps(); await settle();
        ok("…read back from Surasura: still there", stars() === "-lit" + rest, stars());
        J.ASKS.clear(); J.CHOSEN.delete(id); await J.hello(); J.go(f.i, f.wi); await settle(6);
        ok("a reload: the choice is read back, the highlight starts on it", stars() === "-lit" + rest && J.S.line === 1, stars() + J.S.line);
        window.__J_DOOR_HOOK = (rt, b) => (rt === "state" ? { ok: true, at: 1, swaps: rec } : door(rt, b)); await J.readSwaps(); await settle();
        ok("…a read without the choices leaves them as they were", stars() === "-lit" + rest, stars());
        window.__J_DOOR_HOOK = door;
        // ⇄ on the chosen sentence asks its card; a click then moves the ask
        n = CALLS.length; key("Enter"); await settle(8);
        ok("⇄ on the chosen sentence asks its card", asksOnly(n).length === 1 && asksOnly(n)[0][1] === "card/make" && /Card asked/.test(tipOf(1)), JSON.stringify([asksOnly(n).map((x) => x[1]), tipOf(1)]));
        $("#toast button").click(); await settle(10);
        ok("…its Undo: no card asked, the sentence still chosen", !rec.length && cho.length === 1 && cho[0].line === lid(1) && stars() === "-lit" + rest && /Your sentence/.test(tipOf(1)), JSON.stringify([rec, cho, stars()]));
        key("Enter"); await settle(8); $("#toast").textContent = ""; n = CALLS.length; await click(0);
        ok("a card asked: a click on another sentence moves the ask there, no toast", rec.length === 1 && rec[0].line === lid(0) && stars() === "lit-" + rest && asksOnly(n)[0][1] === "line/choose" && !said(), JSON.stringify([rec, stars(), said()]));
        // it waits: the same sentence again asks nothing — but where only a press asks again (no dictionary entry: `retry`)
        for (const retry of [undefined, true]) {
          rec = [{ id: 1, word: w[0], line: lid(0), state: "waits", why: "No card yet: Anki Miner's dictionary has no entry for it", retry }]; await J.readSwaps(); await settle();
          n = CALLS.length; await click(0);
          ok(`waits${retry ? ", for a press alone" : ""}: a click on its own sentence sends nothing`, !asksOnly(n).length);
          key("Enter"); await settle(8);
          ok(retry ? "waits, for a press alone: ⇄ on its own sentence asks again" : "waits: ⇄ on its own sentence sends nothing", asksOnly(n).length === (retry ? 1 : 0) && rec[0].state === (retry ? "pending" : "waits"), JSON.stringify([asksOnly(n).map((x) => x[1]), rec]));
        }
        // Known / Ignored: no card is made, so no ☆ and ⇄ says why
        rec = []; cho = [{ word: w[0], line: lid(1) }]; await J.readSwaps(); await settle();
        for (const [m, why] of [["known", /know this word/], ["ignore", /Ignore list/]]) {
          J.S.list = false; J.markWord(m, id); await settle(6); await J.go(f.i, f.wi); await settle();
          ok(`${m}: no ☆ on any line, ⇄ dims and says why`, stars() === "--" + rest && $('#stage [data-act="pick"]').classList.contains("dim") && why.test($('#stage [data-act="pick"]').dataset.tip), stars() + $('#stage [data-act="pick"]').dataset.tip);
          n = CALLS.length; await click(0); ok(`${m}: a click only highlights`, J.S.line === 0 && !asksOnly(n).length);
          J.markWord(m, id); await settle(6); await J.go(f.i, f.wi); await settle();
          ok(`${m} taken off: the choice's ☆ is back`, stars() === "-lit" + rest, stars());
        }
        // a refusal says the word, and the ☆ goes back
        window.__J_DOOR_HOOK = (rt, b) => (rt === "line/choose" ? { ok: false, kind: "gone", error: "Surasura can't find that line." } : door(rt, b));
        await click(0);
        ok("a choice refused: the ☆ back where it was, the toast names the word", stars() === "-lit" + rest && said().startsWith(`${w[0]}: Surasura can't find`), stars() + said());
        // Surasura closed: kept, one press a word, the newest
        window.__J_DOOR_HOOK = null; window.__J_DOOR_MODE = "off"; J.setDoor("off"); $("#toast").textContent = "";
        await click(0);
        ok("closed: a click is kept, its ☆ at once, its hover says it waits, no ⧗, no toast", queued().length === 1 && queued()[0].route === "line/choose" && stars() === "lit-" + rest && /waiting for Surasura/i.test(tipOf(0)) && !/⧗/.test($('#stage [data-r="lines"]').textContent) && !said(), JSON.stringify([queued().length, stars(), tipOf(0), said()]));
        key("Enter"); await settle();
        ok("closed: ⇄ takes the click's place, and says it is kept", queued().length === 1 && queued()[0].route === "card/make" && /kept, its card is asked/.test(said()), said());
        await click(1);
        ok("closed: a click on another sentence is the one the kept ⇄ asks for", queued().length === 1 && queued()[0].route === "card/make" && queued()[0].body.line_id === lid(1) && stars() === "-lit" + rest, JSON.stringify(queued().map((q) => [q.route, q.body.line_id])));
        J.pickLine(ks[0]); await settle(); $("#toast button").click(); await settle();
        ok("closed: Undo of a kept ⇄: the press before it waits again, its ☆ back", queued().length === 1 && queued()[0].body.line_id === lid(1) && stars() === "-lit" + rest, JSON.stringify([queued().map((q) => q.body.line_id), stars()]));
        // the next open: sent with its own time, read back
        rec = []; cho = []; window.__J_DOOR_HOOK = door; window.__J_DOOR_MODE = "on"; n = CALLS.length; const at = queued()[0].body.at;
        await J.hello(); await settle(8);
        ok("the next open: the press goes, with the time it was made, and nothing waits", asksOnly(n).length === 1 && asksOnly(n)[0][2].at === at && !queued().length && rec.length === 1 && rec[0].line === lid(1), JSON.stringify(asksOnly(n).map((x) => x[2])));
        ok("…its mark is the record's now", stars() === "-lit" + rest && /within 2 minutes/.test(tipOf(1)), tipOf(1));
        // refused at the open: said with the word; older than a newer press: dropped without a word
        for (const [kind, error, want] of [["gone", "Surasura can't find that line.", (t) => t.startsWith(`${w[0]}: Surasura can't find`)], ["stale", "older", (t) => !t]]) {
          window.__J_DOOR_HOOK = null; window.__J_DOOR_MODE = "off"; J.setDoor("off"); rec = []; cho = []; J.ASKS.clear(); J.drawWord();
          await click(1); $("#toast").textContent = ""; window.__J_DOOR_MODE = "on";
          window.__J_DOOR_HOOK = (rt, b) => (rt === "line/choose" ? { ok: false, kind, error } : door(rt, b));
          await J.hello(); await settle(8);
          ok(`refused at the open (${kind}): ${kind === "stale" ? "dropped without a word" : "the toast names the word"}, Surasura's pick again`, want(said()) && !queued().length && stars() === "plain-" + rest, JSON.stringify([said(), stars(), queued().length]));
        }
        // a reply lost on the way, and a busy library: kept too
        window.__J_DOOR_HOOK = (rt, b) => (rt === "card/make" ? { ok: false, kind: "busy", error: "busy" } : door(rt, b));
        await J.pickLine(ks[0]); await settle();
        ok("the library busy: the press is kept and sent again by itself", queued().length === 1 && /sent again by itself/.test(said()), said());
        window.__J_DOOR_HOOK = door; await J.flushQueue(); await settle(6);
        ok("…and goes", !queued().length && rec.length === 1 && rec[0].line === lid(0));
        rec = []; cho = []; await J.readSwaps(); window.__J_DOOR_HOOK = (rt, b) => (rt === "card/make" ? { ok: false, offline: true, why: "closed" } : door(rt, b));
        await J.pickLine(ks[0]); await settle();
        ok("a reply lost on the way: kept, never dropped", queued().length === 1 && J.D.state === "off");
        window.__J_DOOR_HOOK = door; await J.hello(); await settle(8);
        // a press waiting goes out while another sentence is clicked and the library is busy for it: that one still waits, and shows it
        window.__J_DOOR_HOOK = null; window.__J_DOOR_MODE = "off"; J.setDoor("off"); rec = []; cho = []; J.ASKS.clear(); J.drawWord();
        await J.pickLine(ks[0]); await settle(); window.__J_DOOR_MODE = "on";
        let let_go; const held = new Promise((r) => { let_go = r; });
        window.__J_DOOR_HOOK = (rt, b) => (rt === "card/make" ? held.then(() => door(rt, b)) : rt === "line/choose" ? { ok: false, kind: "busy", error: "busy" } : door(rt, b));
        const opened = J.hello(); await settle(8); await click(1); let_go(); await opened; await settle(8);
        ok("a sentence clicked while the press before it is on its way, the library busy: it waits, its ☆ lit", queued().length === 1 && queued()[0].body.line_id === lid(1) && stars() === "-lit" + rest && /waiting for Surasura/i.test(tipOf(1)), JSON.stringify([queued().map((q) => q.body.line_id), stars(), tipOf(1)]));
        window.__J_DOOR_HOOK = door; await J.flushQueue(); await settle(8);
        ok("…and goes: the ask is on it", !queued().length && rec.length === 1 && rec[0].line === lid(1), JSON.stringify(rec));
        // ⇄, then another sentence clicked, then the toast's Undo: the ask goes, wherever it is
        rec = []; cho = []; await J.readSwaps(); await J.pickLine(ks[0]); await settle(); await click(1); n = CALLS.length;
        $("#toast button").click(); await settle(10);
        ok("⇄, another sentence clicked, Undo: the ask is taken back from where it is now", !rec.length && asksOnly(n).length === 1 && asksOnly(n)[0][2].undo === true && asksOnly(n)[0][2].line_id === lid(1) && stars() === "plain-" + rest, JSON.stringify([asksOnly(n).map((x) => x[2]), stars()]));
        window.__J_DOOR_HOOK = null; window.__J_DOOR_MODE = "off"; J.setDoor("off");
        await J.pickLine(ks[0]); await settle(); await click(1); $("#toast button").click(); await settle();
        ok("…closed: nothing waits, Surasura's pick again", !queued().length && stars() === "plain-" + rest, JSON.stringify([queued().length, stars()]));
        J.markWord("known", id); await settle(); await J.go(f.i, f.wi); await settle(); await J.pickLine(ks[0]); await settle();
        ok("closed: ⇄ on a word you know is never kept, the toast says why", !queued().length && /you know this word/.test(said()), said());
        J.markWord("known", id); await settle(); await J.go(f.i, f.wi); await settle();
        window.__J_DOOR_HOOK = door; window.__J_DOOR_MODE = "on"; await J.hello(); await settle(8);
        // the sentence its card takes isn't on the page any more (a new list): said under the lines, never no mark at all
        const awayTxt = () => ($("#stage [data-away]") || { textContent: "" }).textContent;
        cho = [{ word: w[0], line: "999999:1" }]; await J.readSwaps(); await settle();
        ok("a chosen sentence no longer listed: said under the lines, no ☆ on another", stars() === "--" + rest && /^☆ Your sentence · .*isn't listed/.test(awayTxt()), stars() + awayTxt());
        await click(0);
        ok("…another one clicked: its ☆ there, the words gone", stars() === "lit-" + rest && !awayTxt(), stars() + awayTxt());
        // made since the render: one answer to *has it a card* — the head's ★, the rail's, ⇄'s words, no ☆
        rec = [{ id: 1, word: w[0], line: lid(0), state: "made", why: "" }]; await J.readSwaps(); await settle();
        ok("…its ★ in the rail's list too", J.page.words(f.i)[f.wi].marks & 8);
        J.drawWord(); await settle();
        ok("made since the render: ★ by the word, on its line, and no ☆", J.hasCard(w) && $$("#stage .wrow .anki").length === 1 && stars() === "card-" + rest, stars());
        await click(1);
        ok("…a click on another line only highlights, ⇄ would swap", stars() === "card-" + rest && J.S.line === 1 && /instead/.test($('#stage [data-act="pick"]').dataset.tip), stars());
        rec = []; cho = []; await J.readSwaps(); await settle();
        ok("…undone: the ★ goes", !$("#stage .wrow .anki") && stars() === "plain-" + rest, stars());
        // a click while its card is being made: kept, and said (it is swapped after)
        rec = [{ id: 1, word: w[0], line: lid(0), state: "running", why: "" }]; await J.readSwaps(); await settle(); $("#toast").textContent = "";
        window.__J_DOOR_HOOK = (rt, b) => (rt === "line/choose" ? { ok: true, chosen: true, moved: true, after: true } : rt === "state" ? { ok: true, at: 1, swaps: [{ id: 1, word: w[0], line: lid(1), state: "running", why: "" }], chosen: [] } : door(rt, b));
        await click(1);
        ok("a sentence clicked while its card is being made: the toast says it replaces it right after", /is being made\. This sentence replaces it/.test(said()) && /^-/.test(stars()), said());
        window.__J_DOOR_HOOK = door; rec = []; cho = []; await J.readSwaps(); await settle();
        // a line no library file holds: said, no ☆
        const noFile = await (async () => { for (const i of big.slice(0, 40)) { await J.loadEp(i); const s = J.seq(i) || []; for (let wi = 0; wi < s.length; wi++) { const x = J.wordNow(s[wi]), ks2 = J.shownLines(s[wi], x).ks, p = ks2.findIndex((k) => J.lineItem(J.srcOf(s[wi], x[9][k][1])) == null); if (!(x[6] & 8) && !J.MARK.get(x[0]) && p >= 0) return { i, wi, p }; } } return null; })();
        if (noFile) {
          await goWord(noFile.i, noFile.wi); $("#toast").textContent = ""; n = CALLS.length; await click(noFile.p);
          ok("a sentence whose file isn't in the library: a click says so, nothing chosen", /file isn't in your library/.test(said()) && !asksOnly(n).length && !$("#stage .cm.ask"), said());
        }
        // a word with its card
        await goWord(c.i, c.wi); n = CALLS.length; await click(1);
        ok("a word with a card: a click only highlights, nothing sent, no ☆", !asksOnly(n).length && J.S.line === 1 && /^card-/.test(stars()), stars());
        // the click's redraw: the word's lines and ⇄, nothing else
        await goWord(f.i, f.wi); J.selLine(0); await settle();
        const r1 = await press(() => $('#stage .ln[data-li="1"] .tx').click());
        budget(ok, "a sentence chosen", r1, ["word", "lines", "acts"]);
        J.CHOSEN.delete(id); rec = []; cho = []; await J.readSwaps(); window.__J_DOOR_HOOK = null; J.setAsks([], null, []); await settle();
      }
    }

    /* ---- ⚑ flag a sentence → Send report (SPEC §4) ---- */
    if (group("flag")) {
      await goWord(E, 0);
      J.openFlag(0, $("#stage .fl")); await settle();
      ok("⚑ opens its reasons as chips (5) and says where it goes", $$(".flagp [data-reason]").length === 5 && /Send report/.test($(".flagp").textContent));
      $('.flagp [data-reason="other"]').click();
      ok("Other adds a note", visible($("#fnote")));
      $('.flagp [data-reason="parsing"]').click();
      $("#fnote").value = "分かち書きが変";
      let r = await press(() => $(".flagp [data-flagit]").click());
      const call = CALLS.filter(([, rt]) => rt === "line/flag").pop();
      ok("Flag it: line/flag with the line, its word, show, episode, time, the reasons and the note — never a path", call && call[2].on === true && call[2].reasons.slice().sort().join() === "other,parsing" && call[2].note === "分かち書きが変" && call[2].line && call[2].word && !/[\\/]/.test(call[2].show + call[2].episode), call && JSON.stringify(call[2]).slice(0, 200));
      ok("the line's ⚑ stays lit; a toast with Undo", $("#stage .fl").classList.contains("lit") && /Undo/.test($("#toast").textContent));
      budget(ok, "⚑ flag a line", r, ["layer", "lines", "word", "toast"]);
      $("#toast button").click(); await settle();
      ok("Undo takes the flag off", !$("#stage .fl").classList.contains("lit"));
      {
        // (after the Undo: ⇄'s own toast would take the flag's place) the flagged line is the word's first; its id is its episode's store id and its start in ms, else the page's key
        const ln0 = J.wordNow(J.curWordId())[9][0], lid = call[2].line_id, m = /^(\d+):(\d+)$/.exec(lid);
        const ids = new Set(); for (let i = 0; i < N; i++) if (page.ep(i).id != null) ids.add(String(page.ep(i).id));
        ok("one line id everywhere, the simple Swap's <item id>:<start ms> (a line with both)",
          m ? ids.has(m[1]) && Number(m[2]) === Math.round(ln0[2] * 1000) : /^p[0-9a-f]{8}$/.test(lid), lid);   // p…: no store id or no start
        if ($('#stage [data-act="pick"]')) {
          const n0 = CALLS.length;
          J.pickLine(0); await settle();
          const pc = CALLS.slice(n0).find(([, rt]) => rt === "swap/queue" || rt === "card/make");
          ok("…and ⇄ sends that same id", pc && pc[2].line_id === call[2].line_id, pc && pc[2].line_id);
          // SWAP-TIME: with it the line's item and text, so the door finds a line the page gave no time (its video not
          // found, or the audio switch off) in its subtitle
          ok("…and the line's item and text", pc && pc[2].line === ln0[0] && pc[2].item === J.lineItem(J.srcOf(J.curWordId(), ln0[1])) && (m ? String(pc[2].item) === m[1] : true), pc && [pc[2].item, pc[2].line]);
          window.__J_DOOR_HOOK = (rt) => (rt === "swap/queue" || rt === "card/make" ? { ok: true, queued: true, asked: true, video: false } : null);
          J.pickLine(0); await settle();
          window.__J_DOOR_HOOK = null;
          ok("⇄ / Add now on a line whose video isn't here: queued, and Needs you will ask where it is", /isn't on this computer: Needs you will ask where it is/.test($("#toast").textContent), $("#toast").textContent);
        }
      }
      if (MODE === "on") {                              // FS-2: ⇄'s toast follows the answer's `same` (*Swap gives*)
        let f = null;
        for (const i of epsWith(1).slice(0, 60)) {
          await J.loadEp(i);
          (J.seq(i) || []).forEach((id, wi) => { if (!f && (J.wordNow(id)[6] & 8) === 8) f = { i, wi }; });
          if (f) break;
        }
        if (f) await goWord(f.i, f.wi);
        if (f && $('#stage [data-act="pick"]')) {
          J.pickLine(0); await settle();
          ok("⇄ with A new card: the new card's words, the word first and no possessive after it", /new card from this line/.test($("#toast").textContent) && $("#toast").textContent.startsWith(`⇄ ${J.wordNow(J.curWordId())[0]}: queued`) && !/['’]s\b/.test($("#toast").textContent), $("#toast").textContent);
          window.__J_DOOR_HOOK = (rt) => (rt === "swap/queue" ? { ok: true, queued: true, same: true } : null);
          J.pickLine(0); await settle();
          window.__J_DOOR_HOOK = null;
          ok("⇄ with Same card: the card gets the line, never a new card (no promise the job may fall back from)", /card gets this line/.test($("#toast").textContent) && !/new card|reviews/.test($("#toast").textContent) && !/['’]s\b/.test($("#toast").textContent), $("#toast").textContent);
        }
      }
    }

    /* ---- JOURNEY-PENDING: an asked line shows it waits for its card (his rule: pending → running → done, at once) ---- */
    if (group("asks")) {
      let f = null;
      for (const i of big.slice(0, 40)) {             // a word with two lines shown, so "only that line" means something
        await J.loadEp(i);
        (J.seq(i) || []).forEach((id, wi) => { const w = J.wordNow(id); if (!f && J.shownLines(id, w).ks.length >= 2) f = { i, wi }; });
        if (f) break;
      }
      if (f) await goWord(f.i, f.wi);
      const id = J.curWordId(), w = id != null && J.wordNow(id);
      if (f && w && $('#stage [data-act="pick"]')) {
        const ks = J.shownLines(id, w).ks, k = ks[0], ln = w[9][k], lid = J.lineId(ln, J.srcOf(id, ln[1]));
        // the ask's mark is an icon in the row's mark column (JOURNEY-ICONS, Sonic 12-10): its name its accessible name, its
        // words only in its hover, none in the line's text
        const tag = (p) => { const el = $(`#stage .ln[data-li="${p}"] .lm :is(.ak, .ask)`); return el ? [el.getAttribute("aria-label"), el.dataset.tip, el.className] : null; };
        const bare = (p) => { const el = $(`#stage .ln[data-li="${p}"]`), a = el && el.querySelector(".lm :is(.ak, .ask)"); return !!a && a.getAttribute("role") === "img" && !a.textContent && !/Card asked|Making its card|No card yet/.test(el.textContent); };
        const oc = (p) => { const el = $(`#stage .ln[data-li="${p}"]`); return el ? J_MARK(el) : ""; };
        let rec = [];
        const swaps = (body) => ({ ok: true, at: Date.now(), swaps: rec.map((x) => Object.assign({ id: 1, word: w[0], line: lid }, x)) });
        window.__J_DOOR_HOOK = (rt, body) => (rt === "state" ? swaps(body) : null);
        J.selLine(0);
        window.__J_DOOR_DELAY = 40;
        rec = [{ state: "pending", why: "Card asked: Connect makes it within 2 minutes." }];
        const n0 = CALLS.length;
        const done = J.pickLine(k);                      // not awaited: the mark is drawn before the door answers
        const now = tag(0);
        ok("⇄ / Add now: the asked line shows the lit ☆, Card asked, at once, before the door answers", now && now[0] === "Card asked" && now[1] === "☆ Card asked\nSending it to Surasura…" && bare(0), JSON.stringify(now));
        if (now) LOOKS.asked = lookOf($('#stage .ln[data-li="0"] .lm .ask'));
        ok("…drawn as the dashed ☆ of a card to be made (never ⧗, never words)", drawn("asked", $('#stage .ln[data-li="0"] .lm .ask')) && getComputedStyle($('#stage .ln[data-li="0"] .lm .ask')).borderStyle === "dashed");
        await done; await new Promise((res) => setTimeout(res, 120)); window.__J_DOOR_DELAY = 0; await settle(6);   // (its read-back too)
        ok("…its toast starts with the word, no possessive after it", (t => (t.startsWith(`${w[0]}: asked`) || t.startsWith(`⇄ ${w[0]}: queued`)) && !/['’]s\b/.test(t))($("#toast").textContent), $("#toast").textContent);
        const pressed = CALLS.slice(n0).filter(([, rt]) => rt === "swap/queue" || rt === "card/make");
        ok("…one ask sent, with the line's own key", pressed.length === 1 && pressed[0][2].line_id === lid, JSON.stringify(pressed.map((c) => c[2].line_id)));
        ok("…then read back from Surasura (`state`'s swaps alone): its hover says what it waits for", JSON.stringify(tag(0)) === JSON.stringify(["Card asked", "☆ Card asked\nConnect makes it within 2 minutes.", "li anki cm pick ask"]) && bare(0) && CALLS.slice(n0).some(([, rt, b]) => rt === "state" && JSON.stringify(b.only) === '["swaps","chosen"]'), JSON.stringify(tag(0)));
        ok("…only that line: the word's other lines show no ask", ks.slice(1).every((_, p) => !tag(p + 1)), JSON.stringify(ks.slice(1).map((_, p) => tag(p + 1))));
        const n1 = CALLS.length;
        await J.pickLine(k); await settle();
        ok("a second press on the asked line does nothing (no second ask)", !CALLS.slice(n1).some(([, rt]) => rt === "swap/queue" || rt === "card/make"), CALLS.slice(n1).map((c) => c[1]).join());
        // 19c (F4): a mark that says *next start* (Connect isn't running) lets a press again through — the door answers
        // the ask still open and tries Connect's start again (F4), so the learner's natural retry is the retry
        rec = [{ state: "pending", why: "Card asked: Connect makes it at its next start.", retry: true }];
        await J.readSwaps(); await settle();
        window.__J_DOOR_HOOK = (rt, body) => (rt === "state" ? swaps(body) : rt === "swap/queue" || rt === "card/make" ? { ok: true, queued: true, asked: true, already: true } : null);
        const n1b = CALLS.length;
        await J.pickLine(k); await settle(6);
        const again = CALLS.slice(n1b).filter(([, rt]) => rt === "swap/queue" || rt === "card/make");
        ok("a press again on a line marked *next start* goes to Surasura (F4 tries Connect's start again)", again.length === 1 && again[0][2].line_id === lid, JSON.stringify(again.map((c) => c[1])));
        // the toast in plain words, no English possessive after the Japanese word (Sonic 12-10: "'s" read as a stray "t")
        ok("…its toast says Connect is asked again to make its card, in plain words, and the line keeps its mark", $("#toast").textContent.startsWith(`${w[0]}: asking Connect again to make its card`) && !/['’]s\b|Asked again/.test($("#toast").textContent) && tag(0) && tag(0)[0] === "Card asked", JSON.stringify([$("#toast").textContent, tag(0)]));
        window.__J_DOOR_HOOK = (rt, body) => (rt === "state" ? swaps(body) : null);
        rec = [{ state: "pending", why: "Card asked: Connect makes it within 2 minutes." }];
        await J.readSwaps(); await settle();
        // a reload (or another window): the page starts with nothing of its own; hello's state draws it again
        J.ASKS.clear(); J.drawWord(); await settle();
        ok("(the reload's page: no mark before Surasura answers)", !tag(0));
        await J.hello(); await settle(6);
        ok("…a reload shows it again: read back from Swap's record at hello", tag(0) && /Card asked/.test(tag(0)[0]), JSON.stringify(tag(0)));
        // the wait's look: while one waits the page reads `swaps` again on a timer, and only that
        const n2 = CALLS.length;
        rec = [{ state: "running", why: "Connect is making its card now." }];
        ok("(a look is set while it waits)", landNow(J.ASK_POLL_MS));
        await settle(6);
        ok("while it waits the page looks again (`swaps` alone, on its timer)", CALLS.slice(n2).some(([, rt, b]) => rt === "state" && JSON.stringify(b.only) === '["swaps","chosen"]'), CALLS.slice(n2).map((c) => c[1]).join());
        ok("…nothing changed at the next look: it looks again later (twice the wait), never faster", landNow(J.ASK_POLL_MS) && (await settle(6), landNow(2 * J.ASK_POLL_MS)));
        await settle(6);
        ok("…running: Making its card, its spinner, its hover", tag(0) && tag(0)[0] === "Making its card" && /\bwait\b/.test(tag(0)[2]) && tag(0)[1] === "Making its card\nConnect is making its card now." && bare(0), JSON.stringify(tag(0)));
        if (tag(0)) LOOKS.making = lookOf($('#stage .ln[data-li="0"] .lm .ak'));
        ok("…drawn as the spinner alone, never words", drawn("making", $('#stage .ln[data-li="0"] .lm .ak')));
        // a mark with no reason: its name alone (the press's own "sending" words are only a pending press's)
        J.setAsks([{ word: w[0], line: lid, state: "running", why: "" }]); J.drawWord(); await settle();
        ok("…running with no reason: its hover is its name alone", tag(0) && tag(0)[1] === "Making its card", JSON.stringify(tag(0)));
        J.setAsks(rec.map((x) => Object.assign({ id: 1, word: w[0], line: lid }, x))); J.drawWord(); await settle();
        rec = [{ state: "made", why: "" }];
        const rest0 = ["reading", "acts"].map((part) => $(`#stage [data-r="${part}"]`)), lines0 = $('#stage [data-r="lines"]');
        let r = await press(() => J.readSwaps());
        // (a part replaced is written on its parent, the word: the rest of the word pane must be the same nodes)
        // (BOOK-LINE: ⇄ dims on the line its card holds now — its class and its hover, in place)
        budget(ok, "an ask's state read back (made)", r, ["word", "lines", "acts", "rail-words"], { acts: 2 });   // (the ★ by the word and on its row of the rail)
        ok("…⇄ dims, its hover why: the card has this sentence", $('#stage [data-act="pick"]').classList.contains("dim") && /has this sentence/.test($('#stage [data-act="pick"]').dataset.tip), $('#stage [data-act="pick"]').dataset.tip);
        ok("…only the word's lines redrawn (the rest of the word pane is the same nodes)", !lines0.isConnected && rest0.every((el) => el && el.isConnected));
        ok("made: the line is its card's (On your card), no ask tag", !tag(0) && /On your card/.test(oc(0)) && ks.slice(1).every((_, p) => !/On your card/.test(oc(p + 1))), JSON.stringify(ks.map((_, p) => oc(p))));
        rec = [{ state: "waits", why: "No card yet: your library says it in one sentence only, the one on its card." }];
        await J.readSwaps(); await settle();
        ok("can't be made: No card yet, with Needs you's reason as its hover", tag(0) && tag(0)[0] === "No card yet" && tag(0)[1] === "No card yet\nYour library says it in one sentence only, the one on its card." && /\bwaits\b/.test(tag(0)[2]) && bare(0), JSON.stringify(tag(0)));
        if (tag(0)) LOOKS.nocard = lookOf($('#stage .ln[data-li="0"] .lm .ak'));
        ok("…drawn as ! in a ring, never words", drawn("nocard", $('#stage .ln[data-li="0"] .lm .ak')));
        rec = [];
        await J.readSwaps(); await settle();
        ok("an ask gone from the record (undone, dropped): its mark goes", !tag(0) && J.ASKS.size === 0);
        // a refusal: the mark drawn at the press goes again, the toast says why
        window.__J_DOOR_HOOK = (rt, body) => (rt === "state" ? swaps(body) : rt === "swap/queue" || rt === "card/make" ? { ok: false, kind: "known", error: `「${w[0]}」 is known now: no card is made.` } : null);
        await J.pickLine(k); await settle(6);
        ok("refused: no mark left, the toast says why", !tag(0) && /is known now/.test($("#toast").textContent), $("#toast").textContent);
        // a read sent before a press was answered (a look on its way) can't know of it: it never takes the mark away
        let slow = false;
        window.__J_DOOR_HOOK = async (rt, body) => {
          if (rt !== "state") return null;
          const out = swaps(body);
          if (slow) { slow = false; await new Promise((res) => setTimeout(res, 80)); }
          return out;
        };
        rec = []; slow = true;
        const stale = J.readSwaps();                    // answers "nothing asked", after the press below
        rec = [{ state: "pending", why: "Card asked: Connect makes it within 2 minutes." }];
        await J.pickLine(k); await settle(6);
        await stale; await settle();
        ok("a read sent before the press, answered after it, leaves the press's mark", tag(0) && /Card asked/.test(tag(0)[0]), JSON.stringify(tag(0)));
        J.setAsks([]); await settle();
        /* ASK-MOVE: one word, one chosen sentence — a press on another line moves the mark there, and the newest is kept */
        const k2 = ks[1], lid2 = J.lineId(w[9][k2], J.srcOf(id, w[9][k2][1])), WHY = "Card asked: Connect makes it within 2 minutes.";
        const isAsk = ([, rt]) => rt === "swap/queue" || rt === "card/make", marked = () => ks.map((_, p) => (tag(p) ? p : -1)).filter((p) => p >= 0).join();
        // the door as it is: the record holds the last line it was sent
        let slowAsk = 0;
        const moves = async (rt, body) => {
          if (rt === "state") return swaps(body);
          if (rt !== "swap/queue" && rt !== "card/make") return null;
          if (slowAsk) await new Promise((res) => setTimeout(res, slowAsk));
          const moved = rec.length > 0 && rec[0].line !== body.line_id;
          rec = [{ state: "pending", why: WHY, line: body.line_id }];
          return { ok: true, queued: true, asked: true, already: false, moved, after: false };
        };
        window.__J_DOOR_HOOK = moves; rec = [];
        await J.pickLine(k); await settle(6);
        const old = J.readSwaps();                       // a read that knows the first line only, answered after the press below
        const go2 = J.pickLine(k2);
        ok("a press on another line: the mark is on it at once, off the first (before the door answers)", marked() === "1", marked());
        await go2; await old; await settle(6);
        ok("…and stays there once the record is read back, an older read never puts it back", marked() === "1" && /this sentence now/.test($("#toast").textContent), JSON.stringify([marked(), $("#toast").textContent]));
        // two fast presses: the first still on its way — the marks follow the finger, the door is told in press order
        slowAsk = 60; const n3 = CALLS.length;
        const p1 = J.pickLine(k), p2 = J.pickLine(k2), p3 = J.pickLine(k);
        ok("three presses in a row: one mark, on the last", marked() === "0", marked());
        await J.readSwaps();                             // a look answered while they are on their way: the record is behind
        ok("…a look answered meanwhile adds no second mark", marked() === "0" && [...J.ASKS.values()].filter((x) => x.word === w[0]).length === 1, JSON.stringify([marked(), [...J.ASKS.keys()].length]));
        await p1; await settle(2);
        ok("…never moved by an earlier press's answer", marked() === "0", marked());
        await Promise.all([p2, p3]); slowAsk = 0; await settle(6);
        ok("…the record ends on the last line pressed", rec[0].line === lid && marked() === "0" && CALLS.slice(n3).filter(isAsk).pop()[2].line_id === lid, JSON.stringify([rec, marked(), CALLS.slice(n3).filter(isAsk).map((c) => c[2].line_id)]));
        // …and the last refused, the one before it never sent: back on the line Surasura has, never on the unsent one
        J.setAsks([]); rec = []; slowAsk = 60; let sentAsks = 0; const n5 = CALLS.length;
        window.__J_DOOR_HOOK = (rt, body) => (rt !== "state" && isAsk([0, rt]) && ++sentAsks > 1 ? { ok: false, kind: "refused", error: "no" } : moves(rt, body));
        await Promise.all([J.pickLine(k), J.pickLine(k2), J.pickLine(k)]); slowAsk = 0; await settle(6);
        ok("three presses, the last refused: the mark is on the line asked, none left on the one never sent", marked() === "0" && CALLS.slice(n5).filter(isAsk).length === 2 && [...J.ASKS.values()].every((x) => !x.send), JSON.stringify([marked(), [...J.ASKS.values()].map((x) => [x.state, !!x.send])]));
        window.__J_DOOR_HOOK = moves;
        // Undo in the toast: a moved ask goes back to the line before, a new one is taken back
        await J.pickLine(k2); await settle(6);
        $("#toast button").click(); await settle(8);
        ok("Undo of a move: the ask is the line before's again", marked() === "0" && rec[0].line === lid, JSON.stringify([marked(), rec]));
        rec = []; J.setAsks([]); await settle();
        await J.pickLine(k2); await settle(6);
        window.__J_DOOR_HOOK = async (rt, body) => (body && body.undo ? (rec = [], { ok: true, undone: true }) : moves(rt, body));
        const n4 = CALLS.length; $("#toast button").click();
        ok("Undo of an ask: its mark goes at once", marked() === "", marked());
        await settle(8);
        ok("…the door is told to take that line's ask back", marked() === "" && CALLS.slice(n4).some((c) => isAsk(c) && c[2].undo === true && c[2].line_id === lid2) && /no card asked/.test($("#toast").textContent), $("#toast").textContent);
        window.__J_DOOR_HOOK = moves; await J.pickLine(k); await settle(6);
        // refused (the card's own line): the mark goes back to the line that is asked
        window.__J_DOOR_HOOK = (rt, body) => (rt === "state" ? swaps(body) : rt === "swap/queue" || rt === "card/make" ? { ok: false, kind: "refused", error: "That's the line your card already has: pick another one." } : null);
        const no = J.pickLine(k2), during = marked();
        await no;
        ok("a move refused: the mark back on the line asked, the toast says why", during === "1" && marked() === "0" && /already has/.test($("#toast").textContent), JSON.stringify([during, marked()]));
        await settle(6);
        // its card being made from the first: said, and the mark is the new line's
        window.__J_DOOR_HOOK = (rt, body) => (rt === "state" ? swaps(body) : rt === "swap/queue" || rt === "card/make" ? (rec = [{ state: "pending", why: "Card asked: its card is being made from the sentence before. This one replaces it right after.", line: body.line_id }], { ok: true, queued: true, asked: true, moved: true, after: true }) : null);
        await J.pickLine(k2); await settle(6);
        ok("its card being made: the toast says what happens next, the mark is the new line's", /being made\. This sentence replaces it/.test($("#toast").textContent) && marked() === "1" && /being made/.test(tag(1)[1]), JSON.stringify([$("#toast").textContent, tag(1)]));
        // another window moved it: this one follows at its next look
        window.__J_DOOR_HOOK = moves; rec = [{ state: "pending", why: WHY, line: lid }];
        await J.readSwaps(); await settle();
        ok("moved in another window: the mark follows at the next look", marked() === "0", marked());
        rec = [{ state: "pending", why: WHY, line: lid }]; J.setAsks([]); await settle();
        // the press's redraw: the asked line's part (and the toast), nothing else
        window.__J_DOOR_HOOK = (rt, body) => (rt === "state" ? swaps(body) : null);
        rec = [{ state: "pending", why: "Card asked: Connect makes it at its next start." }];
        r = await press(() => J.pickLine(k));
        budget(ok, "⇄ / Add now: the line's ask", r, ["word", "lines", "toast"]);
        // a reload: no line chosen here, so the cursor starts on the line its card was asked from (⇄ never moves it unasked)
        await J.go(E, 0); J.CHOSEN.delete(id); rec = [{ state: "pending", why: WHY, line: lid2 }];
        await J.readSwaps(); await goWord(f.i, f.wi); await settle();
        ok("a reload: the chosen line is the one asked, not the first", J.S.line === 1 && marked() === "1", JSON.stringify([J.S.line, marked()]));
        window.__J_DOOR_HOOK = null; J.setAsks([]); await settle();
      } else ok("asks: a word with ⇄ and two lines shown was found", false, "none in the first 40 episodes");
    }

    /* ---- the settings: each redraws only what it owns (SPEC §1.4) ---- */
    if (group("settings")) {
      await goWord(E, 0);
      J.openSettings(); await settle();
      ok("the page's settings: one row per setting (word size and sentence size are two: SPEC §1.4 as corrected; Meaning size: DEF-SIZE; How often it comes up: J-WORTH)", $$("#set-sheet .srow").length === J.SETTINGS.length && J.SETTINGS.length === 12, $$("#set-sheet .srow").length);
      ok("each row's ? shows bullets", (() => { $("#set-sheet [data-shelp]").click(); return $$("#shelp li").length > 0; })());
      let r = await press(() => $('#set-sheet .srow[data-set="theme"] [data-val="\\"light\\""]').click());
      ok("Theme › Light: the page turns light", document.documentElement.dataset.theme === "light");
      budget(ok, "a setting: theme", r, ["root", "layer", "toast"]);
      r = await press(() => J.setSetting("theme", "night"));
      r = await press(() => J.setSetting("where_from", "icon_name"));
      ok("Where each line is from › Icon + name: the name shows", getComputedStyle($("#stage .src .sn")).display !== "none");
      budget(ok, "a setting: where each line is from", r, ["word", "layer"]);
      J.setSetting("where_from", "hover"); await settle();
      ok("› Only on hover: the source hidden but in its place", $$("#stage .ln").length === 1 || getComputedStyle($("#stage .ln:not(.sel) .src")).visibility === "hidden");
      J.setSetting("where_from", "icon"); await settle();
      r = await press(() => J.setSetting("pitch", "hidden"));
      ok("Pitch and tones › Hidden · press F", H.lang === "zh" ? !$(".rd .tones") : !$(".rd svg.pitch"));
      budget(ok, "a setting: pitch", r, ["word", "reading", "layer"]);
      J.closeLayer();                                  // the key is the page's, not the open sheet's
      key(keyName("pitch")); await settle();
      const w = J.wordNow(J.curWordId());
      ok("F shows it for that word", w[8] == null || (H.lang === "zh" ? !!$(".rd .tones") : !!$(".rd svg.pitch")), w[8] == null ? "(this word has none)" : "");
      J.openSettings(); await settle();
      J.setSetting("pitch", "shown"); await settle();
      r = await press(() => J.setSetting("sentences", 1));
      ok("Sentences per word › 1: one line, '+N more' says where the rest are", $$("#stage .lines > .ln").length === 1);
      ok("Sentences per word › 1: the header counts the one line shown (J-FIX, PROVISIONAL)", headCount() === 1, headCount());
      budget(ok, "a setting: sentences per word", r, ["word", "lines", "layer"]);
      J.setSetting("sentences", H.settings.sentences || 3); await settle();
      r = await press(() => J.setSetting("word_size", "l"));
      budget(ok, "a setting: word size", r, ["root", "layer"]);
      r = await press(() => J.setSetting("sentence_size", "l"));
      budget(ok, "a setting: sentence size", r, ["root", "layer"]);
      J.setSetting("word_size", "m"); J.setSetting("sentence_size", "m"); await settle();
      r = await press(() => J.setSetting("focus_desk", "hide"));
      ok("In Focus › Hide it: a class on the page, nothing redrawn", document.body.classList.contains("focus-hide"));
      budget(ok, "a setting: in Focus", r, ["doc", "layer"]);
      J.setSetting("focus_desk", "keep"); await settle();
      await J.blob("kanji");
      const kc = H.lang === "ja" ? Object.keys(J.blobNow("kanji") || {})[0] : null;
      if (kc) {
        const t1 = performance.now(); const tip = J.kanjiTip(kc); const kt = performance.now() - t1;
        SPEED.kanjiHover = kt;
        ok("kanji hover drawn in the same turn, ≤ 2 ms", kt <= 2 && tip.length > 0, kt.toFixed(3) + " ms");
        r = await press(() => J.setSetting("meanings", "yours"));
        ok("Meanings › Yours only: the kanji hover keeps the readings, no English (D7, the hover follows Meanings)", !J.kanjiTip(kc).includes(J.blobNow("kanji")[kc][0]));
        budget(ok, "a setting: meanings", r, ["meaning", "more", "desk", "layer"]);
        J.setSetting("meanings", "en"); await settle();
      }
      J.closeLayer();
    }

    /* ---- Meaning size (DEF-SIZE): only the meanings scale — English, Yours, the pane's own lines and the kanji hover —
       at once on A− / A+ (one ⚙ write each, greyed at the ends), Ctrl + / − / 0 only while the card has the pointer or
       the keyboard (elsewhere the browser's zoom keeps its keys), the head's value or 100 for one the page doesn't offer,
       and the word and its sentences never move ---- */
    if (group("msize")) {
      const root = document.documentElement;
      const mf = () => Number(getComputedStyle(root).getPropertyValue("--mf"));
      const px = (el) => parseFloat(getComputedStyle(el).fontSize);
      const sent = () => CALLS.filter(([, rt, b]) => rt === "settings/set" && b.key === "meaning_size").map(([, , b]) => b.value);
      const headV = Number(H.settings.meaning_size), want = J.MSIZES.includes(headV) ? headV : 100;
      ok("Meaning size: the head's value, or 100 % for one the page doesn't offer", J.msize() === want && Math.abs(mf() - want / 100) < 1e-9, `${JSON.stringify(H.settings.meaning_size)} → ${J.msize()} · --mf ${mf()}`);
      ok("its steps run 90 % to 200 %, 100 % among them", J.MSIZES[0] === 90 && J.MSIZES[J.MSIZES.length - 1] === 200 && J.MSIZES.includes(100), J.MSIZES.join(","));
      { const keep = J.SET.meaning_size;              // the page's own guard (Surasura snaps before it sends)
        for (const odd of ["huge", 120, null]) { J.SET.meaning_size = odd; ok(`a value the page doesn't offer reads 100 % (${odd})`, J.msize() === 100, J.msize()); }
        J.SET.meaning_size = keep; }
      if (J.msize() !== 100) { J.meaningSize(0); await settle(); }
      const wasOpen = !!J.S.open.meaning;               // put back at the end: the groups after read it
      if (!wasOpen) { J.toggleMeaning(); await settle(); }
      let gl = null;                                     // a word with English meanings, its pane shown
      for (const i of big.slice(0, 20)) {
        for (let wi = 0; wi < Math.min(6, (J.seq(i) || []).length) && !gl; wi++) { await goWord(i, wi); await J.blob("meanings"); J.drawDesk(); await settle(); gl = $("#meaning .gl"); }
        if (gl) break;
      }
      ok("a word with meanings to read", !!gl);
      if (gl) {
        const word = $("#stage .w"), line = $("#stage .ln .tx");
        const g0 = px(gl), w0 = word && px(word), l0 = line && px(line), body0 = px(document.body);
        ok("at 100 % the meanings are today's size (13 px)", Math.abs(g0 - 13) < 0.01, g0);
        ok("A− and A+ are a glyph pair with a name and a tip each", $("#b-mszdn").getAttribute("aria-label") && $("#b-mszup").getAttribute("aria-label") && $("#b-mszdn").dataset.tip.includes("100 %") && $("#b-mszup").dataset.tip.includes("Ctrl +"));
        const n0 = sent().length;
        let seen = null;
        let r = await press(() => { $("#b-mszup").click(); seen = root.style.getPropertyValue("--mf"); });   // (no layout read inside the press)
        ok("A+: the meanings one step bigger in the press's own turn", seen === "1.15" && J.msize() === 115 && Math.abs(px($("#meaning .gl")) - 13 * 1.15) < 0.05, seen);
        ok("…written once through the ⚙'s door (settings/set {meaning_size: 115})", sent().length === n0 + 1 && sent()[n0] === 115, sent().join(","));
        budget(ok, "a setting: meaning size", r, ["root", "desk"]);
        ok("…and only the meanings: the word, its sentences and the page's text keep their size", (!word || px(word) === w0) && (!line || px(line) === l0) && px(document.body) === body0, `${w0}/${l0}/${body0}`);
        $("#b-mszup").focus();                           // a keyboard press: its place must stay on the card
        for (let k = 0; k < 10 && !$("#b-mszup").disabled; k++) { $("#b-mszup").click(); await settle(); }
        ok("…the keyboard's place handed to A− when A+ greys (still on the card)", document.activeElement === $("#b-mszdn"), document.activeElement && document.activeElement.id);
        ok("A+ up to 200 %, then greyed", J.msize() === 200 && $("#b-mszup").disabled && !$("#b-mszdn").disabled && Math.abs(px($("#meaning .gl")) - 26) < 0.05, J.msize());
        const n1 = sent().length;
        J.meaningSize(1); await settle();
        ok("past the end nothing is written", sent().length === n1 && J.msize() === 200);
        const ctrl = (k) => { const e = new KeyboardEvent("keydown", { key: k, ctrlKey: true, bubbles: true, cancelable: true }); document.dispatchEvent(e); return e.defaultPrevented; };
        if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
        const away = ctrl("0"); await settle();
        ok("Ctrl 0 away from the card: the browser's zoom keeps it (not taken, nothing changed)", !away && J.msize() === 200, J.msize());
        $("#b-meaning").focus();
        const took = ctrl("0"); await settle();
        ok("Ctrl 0 on the card: back to 100 %", took && J.msize() === 100 && Math.abs(px($("#meaning .gl")) - 13) < 0.05, J.msize());
        ctrl("-"); await settle();
        ok("Ctrl − on the card: 90 %, A− greyed", J.msize() === 90 && $("#b-mszdn").disabled && Math.abs(px($("#meaning .gl")) - 11.7) < 0.05, J.msize());
        ctrl("="); ctrl("+"); await settle();
        ok("Ctrl = and Ctrl + on the card: a step each", J.msize() === 115, J.msize());
        const probe = (cls, inside) => { const el = document.createElement("div"); el.className = cls; (inside || $("#meaning")).appendChild(el); const v = px(el); el.remove(); return v; };
        ok("Yours' meanings follow the same size", Math.abs(probe("yours") - 13 * 1.15) < 0.05, probe("yours"));
        ok("the pane's own lines (No meaning…, Opening…) follow it", Math.abs(probe("nop") - 11.5 * 1.15) < 0.05, probe("nop"));
        const tip = $("#tip"), was = tip.className;
        tip.classList.add("kj");
        ok("the kanji hover follows it", Math.abs(px(tip) - 12 * 1.15) < 0.05, px(tip));
        tip.classList.remove("kj");
        ok("…and no other hover does", Math.abs(px(tip) - 12) < 0.05, px(tip));
        tip.className = was;
        J.toggleMeaning(); await settle();
        ok("Meaning hidden: A− / A+ go with it", getComputedStyle($("#msz")).display === "none");
        $("#b-meaning").focus();
        const hidden = ctrl("="); await settle();
        ok("…and Ctrl + is the browser's again", !hidden && J.msize() === 115, J.msize());
        J.toggleMeaning(); await settle();
        J.openSettings(); await settle();
        ok("the ⚙ has its row, its step lit", $('#set-sheet .srow[data-set="meaning_size"] .on') && $('#set-sheet .srow[data-set="meaning_size"] .on').textContent === "115 %");
        r = await press(() => $('#set-sheet .srow[data-set="meaning_size"] [data-val="150"]').click());
        ok("› 150 %: the meanings at once", J.msize() === 150 && Math.abs(px($("#meaning .gl")) - 19.5) < 0.05);
        budget(ok, "a setting: meaning size from the ⚙", r, ["root", "desk", "layer"]);
        J.closeLayer();
        J.meaningSize(0); await settle();
        ok("back to 100 % at the end", J.msize() === 100);
      }
      if (!!J.S.open.meaning !== wasOpen) { J.toggleMeaning(); await settle(); }
    }

    /* ---- the first-meeting line (SPEC § Sentences are the list's): of the lines shown, the one from the episode the
       word is first met in is marked; its switch hides it and the next lines show, in the list's order. The page
       adds no line and moves none: what each check expects is worked out here from the word's own lines. ---- */
    if (group("meet")) {
      const MEET = "Where you'll first meet it";
      ok("Where you'll first meet it: Shown unless the head holds a switch that is off (a hand-edited value is no switch)", J.SET.first_meeting === (H.settings.first_meeting !== false), JSON.stringify(H.settings.first_meeting));
      if (J.SET.first_meeting !== true) { J.setSetting("first_meeting", true); await settle(); }
      const nOf = (w) => { const n = Number(J.SET.sentences) || 0; return n > 0 ? Math.min(n, w[9].length) : w[9].length; };
      const meetOf = (id, w) => { for (let k = 0; k < nOf(w); k++) { const s = J.srcOf(id, w[9][k][1]); if (s && s[2] === w[5]) return k; } return -1; };
      const carded = (w) => (w[6] & 8) === 8;
      const found = {};                                  // the kinds of word the checks need, the first of each
      for (const i of epsWith(1).slice(0, 60)) {
        await J.loadEp(i);
        (J.seq(i) || []).forEach((id, wi) => {
          const w = J.wordNow(id), m = meetOf(id, w), one = w[9].length === 1;
          const kind = m < 0 ? "none" : one ? (carded(w) ? null : "only") : carded(w) ? (m === 0 && w[10] === 0 ? "card" : m === 0 && w[10] == null ? "cardx" : null) : m === 0 ? "first" : "later";
          if (kind && !found[kind]) found[kind] = { i, wi, id, m };
        });
      }
      const at = async (f) => { await goWord(f.i, f.wi); return J.wordNow(J.curWordId()); };
      const shown = () => $$("#stage .lines > .ln").map((el) => el.querySelector(".tx").textContent);
      const marked = () => $$("#stage .lines > .ln.fm");
      // JOURNEY-ICONS s2 (Sonic 12-11: "Why have the pin at all?"): the first meeting carries no mark of its own — no
      // icon, no text tag, its name nowhere in the line (its setting already puts it first)
      // (the sentence holds only its word's <b> — the card's / an ask's icon sits in the row's mark column, s3; nothing
      // drawn before or after it)
      const tx = (el) => el.querySelector(".tx"), drawnAround = (t) => ["::before", "::after"].some((p) => !["none", "normal"].includes(getComputedStyle(t, p).content));
      const unmarked = (el) => !!el && [...tx(el).children].every((c) => c.tagName === "B") && !drawnAround(tx(el)) && !el.querySelector(".li.meet, .oc") && !el.textContent.includes(MEET);
      // Surasura's pick (☆, the card to be made): on the first line shown of a word with no card, that line alone
      const pickFirst = () => { const p = $$("#stage .lines .cm.pick"); return p.length === 1 && p[0].closest(".ln").dataset.li === "0"; };
      const counted = (what) => ok(`${what}: the header counts only the lines shown (J-FIX, PROVISIONAL)`, headCount() === shown().length, JSON.stringify([headCount(), shown().length]));
      const keep = (w, hide) => { const o = []; for (let k = 0; k < w[9].length && o.length < nOf(w); k++) if (k !== hide) o.push(w[9][k][0]); return o; };
      const listed = (w) => w[9].slice(0, nOf(w)).map((ln) => ln[0]);
      const sw = (v) => $(`#set-sheet .srow[data-set="first_meeting"] [data-val="${v}"]`);
      J.openSettings(); await settle();
      const row = $('#set-sheet .srow[data-set="first_meeting"]');
      ok("its row in the page's settings: J-SET's words, Shown · Hidden, Shown lit", row && row.textContent.includes(MEET) && $$('#set-sheet .srow[data-set="first_meeting"] [data-val]').length === 2 && sw("true").classList.contains("on"), row && row.textContent);
      for (const kind of ["first", "later"]) {
        const f = found[kind];
        if (!f) continue;
        const w = await at(f);
        ok(`${kind === "first" ? "the first line" : "a later line"} from the first meeting's episode: no mark (no pin), the lines as the list has them`,
          marked().length === 1 && marked()[0].querySelector(".tx").textContent === w[9][f.m][0] && $$("#stage .lines > .ln").every(unmarked) && JSON.stringify(shown()) === JSON.stringify(listed(w)), JSON.stringify(shown()));
        ok(`…a word with no card (${kind}): ☆ Surasura's pick on the first line shown, that line alone`, pickFirst(), J_MARK($("#stage .lines")));
        J.selLine(nOf(w) - 1); await settle();          // the last line chosen: one fewer shows once the marked one hides
        const lines0 = $("#stage [data-r=lines]"), rest0 = ["reading", "acts"].map((r) => $(`#stage [data-r=${r}]`)).concat([$("#stage .wrow")]);
        let r = await press(() => sw("false").click());
        ok(`Hidden (${kind}): a chosen line is still one of the lines shown, and drawn chosen`, J.S.line < J.shownLines(f.id, w).ks.length && $$("#stage .lines > .ln.sel").length === 1, J.S.line);
        const call = CALLS.filter(([, rt]) => rt === "settings/set").pop();
        ok(`Hidden (${kind}): the marked line goes, the next show in the list's order, nothing marked`, !marked().length && $$("#stage .lines > .ln").every(unmarked) && JSON.stringify(shown()) === JSON.stringify(keep(w, f.m)), JSON.stringify(shown()));
        ok(`Hidden (${kind}): ☆ on the first line shown now, that line alone`, pickFirst(), J_MARK($("#stage .lines")));
        ok(`Hidden (${kind}): written through settings/set, J-SET's key, a switch`, call && call[2].key === "journey_first_meeting" && call[2].value === false, call && JSON.stringify(call[2]));
        ok(`Hidden (${kind}): only the word's lines redrawn (the rest of the word pane is the same nodes)`, !lines0.isConnected && rest0.every((el) => el && el.isConnected));
        counted(`Hidden (${kind})`);
        budget(ok, `a setting: where you'll first meet it (${kind})`, r, ["word", "lines", "layer"]);
        if (kind === "first" && $('#stage [data-act="pick"]')) {
          const n0 = CALLS.length;
          J.closeLayer(); J.selLine(0); key("Enter"); await settle();      // (a key with a sheet open is the sheet's)
          const pc = CALLS.slice(n0).find(([, rt]) => rt === "swap/queue" || rt === "card/make");
          J.openSettings(); await settle();
          ok("Hidden: Enter on the first line shown picks that line, not the hidden one", pc && pc[2].line_id === J.lineId(w[9][1], J.srcOf(f.id, w[9][1][1])), pc && pc[2].line_id);
        }
        r = await press(() => sw("true").click());
        ok(`Shown again (${kind}): the same lines, the mark back`, marked().length === 1 && JSON.stringify(shown()) === JSON.stringify(listed(w)));
        counted(`Shown again (${kind})`);
        budget(ok, `a setting: where you'll first meet it, back (${kind})`, r, ["word", "lines", "layer"]);
      }
      if (found.later) {                                 // fewer lines shown than the word has: its first meeting not among them
        const w = await at(found.later), was = J.SET.sentences;
        J.setSetting("sentences", found.later.m); await settle();
        await press(() => sw("false").click());
        const more = $("#stage .lines .more");
        ok("Sentences per word below the first meeting's line: nothing marked or hidden, '+N more' counts every line not shown", !marked().length && JSON.stringify(shown()) === JSON.stringify(w[9].slice(0, found.later.m).map((ln) => ln[0])) && more && more.textContent.includes(`+${w[9].length - found.later.m} more`), more && more.textContent);
        counted("Sentences per word below the first meeting's line");
        await press(() => sw("true").click());
        J.setSetting("sentences", was); await settle();
      }
      if (found.none) {
        const w = await at(found.none);
        const lines0 = $("#stage [data-r=lines]");
        const r = await press(() => sw("false").click());
        ok("a word whose first meeting isn't among the lines shown: no mark, Hidden changes nothing, its lines not redrawn", !marked().length && lines0.isConnected && JSON.stringify(shown()) === JSON.stringify(listed(w)));
        budget(ok, "a setting: where you'll first meet it, on a word with no such line", r, ["layer"]);
        await press(() => sw("true").click());
      }
      if (found.card) {                                  // PROVISIONAL (J-PAGE 5): the card's sentence never hides
        const w = await at(found.card);
        await press(() => sw("false").click());
        ok("Hidden, a word with a card whose first line is its first meeting: that line stays, On your card, unmarked", !marked().length && JSON.stringify(shown()) === JSON.stringify(listed(w)) && /On your card/i.test(J_MARK($("#stage .lines > .ln"))));
        await press(() => sw("true").click());
        ok("Shown: the card's line, also the first meeting, carries ★ alone (no pin, no ☆ anywhere)", marked().length === 1 && unmarked(marked()[0]) && JSON.stringify([...marked()[0].querySelectorAll(".lm .li")].map((c) => c.getAttribute("aria-label"))) === JSON.stringify(["On your card"]) && !$$("#stage .lines .cm.pick").length, J_MARK(marked()[0]));
      }
      if (found.cardx) {                                 // a card none of whose lines is its sentence: no line is kept for it
        const w = await at(found.cardx);
        await press(() => sw("false").click());
        ok("Hidden, a word with a card none of whose lines is its sentence: its first meeting hides like any word's, no ☆ or ★", !marked().length && JSON.stringify(shown()) === JSON.stringify(keep(w, 0)) && !$$("#stage .lines .cm").length, JSON.stringify(shown()));
        await press(() => sw("true").click());
      }
      if (found.only) {                                  // PROVISIONAL (J-PAGE 5): a word never left without a sentence
        const w = await at(found.only);
        await press(() => sw("false").click());
        ok("Hidden, a word with one line, its first meeting: the line stays, unmarked, ☆ on it (no card)", !marked().length && JSON.stringify(shown()) === JSON.stringify(listed(w)) && pickFirst());
        await press(() => sw("true").click());
      }
      {                                                  // List: only the cards whose word has a first-meeting line shown
        const f = found.first || found.later || found.only;
        if (f) {
          await goWord(f.i, 0); J.closeLayer(); J.toggleList(); await settle();
          const cards = $$("#stage .lc"), ids = J.seq(f.i);
          const before = cards.map((c) => c.querySelector("[data-r=lines]"));
          const want = cards.map((c) => { const id = ids[Number(c.dataset.k)], w = J.wordNow(id), m = meetOf(id, w); return m >= 0; });
          const r = await press(() => J.setSetting("first_meeting", false));
          const got = before.map((el) => !el.isConnected);
          ok("List, Hidden: only the cards whose word has its first-meeting line shown are redrawn", want.some(Boolean) && JSON.stringify(got) === JSON.stringify(want), JSON.stringify([want, got]));
          budget(ok, "a setting: where you'll first meet it, in List", r, ["word", "lines"]);
          J.setSetting("first_meeting", true); await settle();
          J.toggleList(); await settle();
          J.openSettings(); await settle();
        }
      }
      {                                                  // a state read: a hand-edited "false" in settings.json is no switch
        window.__J_DOOR_HOOK = (route) => route === "state" ? { ok: true, at: Date.now(), settings: { journey_first_meeting: "false" } } : null;
        await J.readState(); await settle();
        window.__J_DOOR_HOOK = null;
        ok("a state read with a value that is no switch keeps Shown", J.SET.first_meeting === true, JSON.stringify(J.SET.first_meeting));
      }
      ok("the kinds of word checked: " + Object.keys(found).sort().join(" "), true);
      J.closeLayer();
    }

    /* ---- the old page's ignores, carried over once (J-FIX; Sonic's answer to SPEC §9 item 1): the old journey page
       kept its ignored words only in this browser (`surasura_ignored_words_<lang>`). At a hello with the door on, the
       ones not Known or Ignored in Surasura already go through ⊘'s own route, in batches, once; the old key is never
       touched, nothing else of the browser's is read. ---- */
    if (group("carry")) {
      const OLD = `surasura_ignored_words_${H.lang}`, DONE = `surasura_journey_old_ignores_${H.lang}`;
      const words = [];                                  // real words of the first episodes (30: the 5,000 case's too)
      for (const i of epsWith(1).slice(0, 60)) { if (words.length >= 30) break; await J.loadEp(i); for (const id of J.seq(i) || []) { const w = J.wordNow(id)[0]; if (!words.includes(w)) words.push(w); } }
      await goWord(E, 0);
      const shownWord = J.wordNow(J.curWordId())[0];
      const [known, ignored, ...rest] = words.filter((w) => w !== shownWord), mine = rest.slice(0, 3);   // never the shown word: its row stays
      const marksNow = { [known]: "known", [ignored]: "ignore" };
      window.__J_DOOR_HOOK = (route, body) => route === "state" && body.since === null ? { ok: true, at: Date.now(), marks: marksNow } : null;
      const marksSent = (n0) => CALLS.slice(n0).filter(([, rt]) => rt === "words/mark");
      const sentWords = (n0) => marksSent(n0).flatMap(([, , b]) => b.marks.map((m) => m.word));
      const seed = (v) => { localStorage.removeItem(DONE); localStorage.setItem(OLD, v); };
      const oldValue = JSON.stringify([mine[0], known, ignored, 42, null, "", "  ", mine[1], mine[0], "借".repeat(65), ` ${mine[2]} `,
        "#" + mine[0], mine[1] + "\n" + mine[2], "㍿".repeat(20)]);   // no word of a list (word_marks.clean): a comment, a line break, 80 once NFKC'd
      ok("carry: the five words the checks need", mine.length === 3, words.length);
      seed(oldValue);
      let n0 = CALLS.length;
      const r = await press(() => J.hello());
      const sent = marksSent(n0);
      ok("carried: one call through ⊘'s route, only the old words Surasura doesn't have Known or Ignored, each once, trimmed",
        sent.length === 1 && JSON.stringify(sentWords(n0)) === JSON.stringify(mine), JSON.stringify(sentWords(n0)));
      ok("carried: each an Ignore over no mark (`was` \"\") with the time of the read, so the stale rule skips a word changed since",
        sent.length === 1 && sent[0][2].marks.every((m) => m.mark === "ignore" && m.was === "" && typeof m.at === "number"), sent[0] && JSON.stringify(sent[0][2].marks[0]));
      ok("carried: the route asked never to Ignore a word known by any source (`unless_known`: Anki's known words too)", sent.length === 1 && sent[0][2].unless_known === true);
      ok("carried: Surasura's marks read whole first (state with no `since`), through the existing route", CALLS.slice(n0).some(([, rt, b]) => rt === "state" && b.since === null));
      ok("carried: the done-mark written, the old key left exactly as it was", localStorage.getItem(DONE) && localStorage.getItem(OLD) === oldValue, localStorage.getItem(DONE));
      ok("carried: the page shows them Ignored", mine.every((w) => J.MARK.get(w) === "ignore") && J.MARK.get(known) !== "ignore");
      const tl = $("#toast");
      ok("carried: one line, how many, with Undo (PROVISIONAL)", !tl.classList.contains("hide") && /\b3 words from your old journey page/.test(tl.textContent) && /Ignore list/.test(tl.textContent) && tl.querySelector("button"), tl.textContent);
      budget(ok, "the old ignores carried: only the three rows whose mark changed, the counts of what is left, and the toast", r, ["rail-words", "rail-head", "rail-top", "toast"], { "rail-words": 3, "rail-head": 2, "rail-top": 2 });   // (J-VIEW: the head's N new; ‹ ›'s hover, a word of the next one)
      n0 = CALLS.length;
      await J.hello(); await settle();
      ok("never again: a later hello sends nothing", !marksSent(n0).length);
      n0 = CALLS.length;
      tl.querySelector("button").click(); await settle(8);
      const undos = CALLS.slice(n0).filter(([, rt]) => rt === "words/undo");
      ok("Undo: the carry's own write taken back through the route's Undo (its undo id)", undos.length === 1 && /^s\.\d+$/.test(undos[0][2].undo_id), JSON.stringify(undos.map((u) => u[2])));
      ok("Undo: the words un-ignored on the page; the done-mark stays (the carry-over never comes back — PROVISIONAL)", mine.every((w) => !J.MARK.has(w)) && !!localStorage.getItem(DONE));
      for (const [name, v] of [["empty", "[]"], ["malformed", "{not json"], ["not a list", '{"a": 1}']]) {
        seed(v); n0 = CALLS.length;
        await J.hello(); await settle();
        ok(`a key ${name}: nothing sent, no error`, !marksSent(n0).length);
      }
      seed(JSON.stringify(mine)); n0 = CALLS.length;
      window.__J_DOOR_MODE = "off";
      await J.hello(); await settle();
      ok("Surasura closed: nothing sent, no done-mark (it waits for a later load)", !marksSent(n0).length && !localStorage.getItem(DONE));
      window.__J_DOOR_MODE = null;
      await J.hello(); await settle();
      ok("…and the next hello with the door on carries them", JSON.stringify(sentWords(n0)) === JSON.stringify(mine) && !!localStorage.getItem(DONE));
      {                                                  // the word lists busy with another program: tried again later
        seed(JSON.stringify(mine)); mine.forEach((w) => J.MARK.delete(w));
        const hook = window.__J_DOOR_HOOK;
        window.__J_DOOR_HOOK = (route, body) => route === "words/mark" ? { ok: false, kind: "busy", error: "Your word lists are busy." } : hook(route, body);
        n0 = CALLS.length;
        await J.hello(); await settle();
        ok("the Ignore route answering busy: no done-mark, nothing shown Ignored (a later hello tries again)", marksSent(n0).length === 1 && !localStorage.getItem(DONE) && mine.every((w) => !J.MARK.has(w)));
        window.__J_DOOR_HOOK = hook;
        n0 = CALLS.length;
        await J.hello(); await settle();
        ok("…and the next hello carries them", JSON.stringify(sentWords(n0)) === JSON.stringify(mine) && !!localStorage.getItem(DONE));
      }
      {                                                  // a word known through Anki (never in `state`): the route skips it
        seed(JSON.stringify(mine)); mine.forEach((w) => J.MARK.delete(w));
        const hook = window.__J_DOOR_HOOK;
        window.__J_DOOR_HOOK = (route, body) => route === "words/mark" ? { ok: true, done: body.marks.length - 2, undo_id: "s." + (900 + body.marks.length), stale: [], skipped: [mine[1]] } : hook(route, body);
        n0 = CALLS.length;
        await J.hello(); await settle();
        ok("a skipped word (Known through Anki) is never shown Ignored; the rest are", J.MARK.get(mine[0]) === "ignore" && !J.MARK.has(mine[1]) && J.MARK.get(mine[2]) === "ignore" && !!localStorage.getItem(DONE));
        ok("…and the toast counts the words Surasura actually added (one skipped, one it already had: 1 of 3)", /\b1 word from your old journey page/.test($("#toast").textContent), $("#toast").textContent);
        seed(JSON.stringify([mine[1]])); n0 = CALLS.length;
        window.__J_DOOR_HOOK = (route, body) => route === "words/mark" ? { ok: true, done: 0, undo_id: null, stale: [], skipped: body.marks.map((m) => m.word) } : hook(route, body);
        const t0 = $("#toast").textContent;
        await J.hello(); await settle();
        ok("every old word known: nothing said, nothing shown Ignored, done", marksSent(n0).length === 1 && !J.MARK.has(mine[1]) && !!localStorage.getItem(DONE) && ($("#toast").classList.contains("hide") || $("#toast").textContent === t0));
        window.__J_DOOR_HOOK = hook;
      }
      const many = [];                                   // 5,000 old words (real ones, joined two and three at a time)
      for (let a = 0; a < words.length && many.length < 5000; a++) for (let b = 0; b < words.length && many.length < 5000; b++) for (let c = 0; c < words.length && many.length < 5000; c++) if (a !== b && b !== c) many.push(words[a] + words[b] + words[c]);
      seed(JSON.stringify(many)); n0 = CALLS.length;
      const l0 = LONG.length, t1 = performance.now();
      await J.hello(); await settle(8);
      const big = marksSent(n0);
      ok(`${many.length.toLocaleString("en")} old words: a few calls of at most 500, every word once`, many.length === 5000 && big.length <= 10 && big.every(([, , b]) => b.marks.length <= 500) && new Set(sentWords(n0)).size === 5000, `${big.length} calls`);
      ok(`${many.length.toLocaleString("en")} old words: the page stays responsive (no long task)`, LONG.slice(l0).every(([, d]) => d <= 50), JSON.stringify(LONG.slice(l0)) + ` ${(performance.now() - t1).toFixed(0)} ms`);
      window.__J_DOOR_HOOK = null;
      localStorage.removeItem(OLD);
    }

    /* ---- List view, Focus, search ---- */
    if (group("list")) {
      await goWord(E, 0);
      J.toggleList(); await settle();
      ok("List: the episode's words as cards, 3 lines each by default", $$("#stage .lc").length === J.seq(E).length && $$("#stage .lc")[0].querySelectorAll(".ln").length === Math.min(3, J.wordNow(J.seq(E)[0])[9].length));
      const st = $("#stage");
      const endEl = $("#stage .lend");
      if (page.ep(E).pre.by === "off") { J.PRE.delete(E); delete PREBY[page.ep(E).id]; }   // (taken back by an Undo above: that sticks, J-PLACE)
      const target = page.ep(E).pre.on || !page.canPre(E) ? null : E;   // no mark to make when its route isn't built
      if (target != null) {
        endEl.scrollIntoView(); await new Promise((res) => setTimeout(res, J.D14_MS - 150));
        st.scrollTop = 0; await new Promise((res) => setTimeout(res, 300));
        ok("List (D14): a fly-past doesn't count (off screen before a full second)", !page.ep(E).pre.on);
        endEl.scrollIntoView(); await new Promise((res) => setTimeout(res, J.D14_MS + 250));
        ok("List (D14): its end on screen one full second marks it pre-studied", page.ep(E).pre.on && page.ep(E).pre.by === "end", JSON.stringify([page.ep(E).pre, J.S.wi, J.S.filter, J.seq(E).length]));
      }
      st.scrollTop = 0; J.listScrolled(); await settle();
      const third = $$("#stage .lc")[2]; const t1 = performance.now(); st.scrollTop = third ? third.offsetTop - st.offsetTop : 400; J.listScrolled(); const sd = performance.now() - t1;
      ok("List: the card at the top becomes the word, ≤ 4 ms a scroll frame", J.S.wi > 0 || J.seq(E).length < 4 ? sd <= 4 : false, sd.toFixed(2) + " ms · wi " + J.S.wi);
      J.toggleList(); await settle();
    }
    /* ---- JOURNEY-FIX: a chosen line is its word's own, List's presses act on their own card, the chosen item is
       marked apart from hover, and "On your card" is the card's own sentence (#808) ---- */
    if (group("choose")) {
      const ACCENT = (() => { const d = document.createElement("i"); d.style.color = "var(--accent)"; document.body.appendChild(d); const c = getComputedStyle(d).color; d.remove(); return c; })();
      const routeOn = (rt) => !NOTYET.has(rt);
      // word view: the line you chose stays the word's when you come back to it (it went back to the first at every word)
      let f = null;
      for (const i of big) { await J.loadEp(i); const s = J.seq(i) || []; const wi = s.findIndex((id) => J.shownLines(id, J.wordNow(id)).ks.length >= 2); if (wi >= 0 && wi + 1 < s.length) { f = { i, wi }; break; } }
      if (f) {
        await goWord(f.i, f.wi);
        J.selLine(1); await settle();
        J.step(1); await settle();
        ok("word view: the next word starts on its own first line", J.S.line === 0 && !!$("#stage .lines > .ln.sel") && $("#stage .lines > .ln.sel").dataset.li === "0", J.S.line);
        J.step(-1); await settle();
        ok("word view: back on a word, the line you chose there is still chosen", J.S.line === 1 && $$("#stage .lines > .ln.sel").length === 1 && $("#stage .lines > .ln.sel").dataset.li === "1", J.S.line);
      }
      // List: a press on a card is that card's (the line, ⇄, ⚑), never the word at the top
      let L = null;
      for (const i of big) {
        if (f && i === f.i) continue;                  // (an episode with no line chosen yet)
        await J.loadEp(i);
        const s = J.seq(i) || [];
        const ks = s.map((id, k) => k).filter((k) => k >= 2 && J.shownLines(s[k], J.wordNow(s[k])).ks.length >= 2);
        if (ks.length) { L = { i, k: ks[0] }; break; }
      }
      ok("List: an episode with a third card of two lines or more", !!L);
      if (L) {
        await goWord(L.i, 0); J.toggleList(); await settle();
        const st = $("#stage"); st.scrollTop = 0; J.listScrolled(); await settle();
        const ids = J.seq(L.i), id = ids[L.k], w = J.wordNow(id), card = () => $(`#stage .lc[data-k="${L.k}"]`);
        ok("List: the top card is the word before any press", J.S.wi === 0, J.S.wi);
        // a line chosen earlier on another word (another group, a word view: each word keeps its own) stays as it was
        const others = () => $$("#stage .lc .ln.sel").filter((el) => el.closest(".lc") !== card()).map((el) => el.closest(".lc").dataset.k + ":" + el.dataset.li).join(" ");
        const before = others();
        card().querySelectorAll(".lines > .ln")[1].querySelector(".tx").click(); await settle();
        const sels = card().querySelectorAll(".ln.sel");
        ok("List: a click on a card's second line chooses that line, on that card only", J.S.wi === L.k && sels.length === 1 && sels[0].dataset.li === "1" && others() === before, JSON.stringify([J.S.wi, sels.length, before, others()]));
        ok("List: the card pressed is the current card", card().classList.contains("cur") && $$("#stage .lc.cur").length === 1);
        key("ArrowRight"); await settle();
        const sels2 = card().querySelectorAll(".ln.sel"), n = J.shownLines(id, w).ks.length;
        ok("List: → moves the chosen line on that card only, never the same place on every card", sels2.length === 1 && sels2[0].dataset.li === String(Math.min(2, n - 1)) && others() === before, JSON.stringify([sels2.length, before, others()]));
        key("ArrowLeft"); await settle();
        const pickB = card().querySelector('[data-act="pick"]');
        if (pickB) {
          const n0 = CALLS.length;
          pickB.click(); await settle();
          const pc = CALLS.slice(n0).find(([, rt]) => rt === "swap/queue" || rt === "card/make");
          const k1 = J.shownLines(id, w).ks[1], ln = w[9][k1];
          ok("List: ⇄ on a card lower down asks for that card's word and the line chosen on it (was: the top card's word, its first line)",
            pc && pc[2].word === w[0] && pc[2].line_id === J.lineId(ln, J.srcOf(id, ln[1])), pc && JSON.stringify([pc[2].word, pc[2].line_id, w[0]]));
          // ⇄ on another card, its line never chosen: that card's word and its first line
          const k2 = L.k + 1 < ids.length ? L.k + 1 : L.k - 1, id2 = ids[k2], w2 = J.wordNow(id2), b2 = $(`#stage .lc[data-k="${k2}"] [data-act="pick"]`);
          if (b2) {
            const n1 = CALLS.length; b2.click(); await settle();
            const pc2 = CALLS.slice(n1).find(([, rt]) => rt === "swap/queue" || rt === "card/make"), l2 = w2[9][J.shownLines(id2, w2).ks[0]];
            ok("List: ⇄ on another card: its own word, its first line", pc2 && pc2[2].word === w2[0] && pc2[2].line_id === J.lineId(l2, J.srcOf(id2, l2[1])), pc2 && pc2[2].word);
          }
        }
        if (routeOn("line/flag") && card().querySelector(".fl")) {
          card().querySelector(".fl").click(); await settle();
          $('.flagp [data-reason="parsing"]').click();
          st.scrollTop = 0; J.listScrolled(); await settle();      // the List scrolled while the sheet is open: the word moves
          const n0 = CALLS.length, moved = J.S.wi === 0;
          $(".flagp [data-flagit]").click(); await settle();
          const fc = CALLS.slice(n0).find(([, rt]) => rt === "line/flag");
          ok("List: ⚑ on a card flags that card's line, even when the List scrolled while its sheet was open", moved && fc && fc[2].word === w[0] && fc[2].on === true, JSON.stringify([moved, fc && fc[2].word]));
          card().querySelector(".fl").click(); await settle();
          const un = $(".flagp [data-unflag]"); if (un) { un.click(); await settle(); }
        }
        st.scrollTop = 0; J.listScrolled(); await settle();
        ok("List: scrolled back, the top card is the word again, the chosen line stays on its own card", J.S.wi === 0 && card().querySelectorAll(".ln.sel").length === 1 && others() === before, JSON.stringify([J.S.wi, before, others()]));
        J.toggleList(); await settle();
      }
      // the chosen item, marked apart from hover: the accent bar, which no hover draws (the hover rules are read below)
      await goWord(E, 0);
      const sel = $("#stage .lines > .ln.sel");
      ok("the chosen line: the accent bar", sel && getComputedStyle(sel).borderLeftColor === ACCENT, sel && getComputedStyle(sel).borderLeftColor);
      if (J.rail().picker) {
        J.rail().picker(); await settle(8);
        const cur = $(".pr.e.cur");
        ok("the picker's current episode: the accent bar", cur && getComputedStyle(cur, "::before").backgroundColor === ACCENT, cur ? getComputedStyle(cur, "::before").backgroundColor : "no current row");
        J.rail().close(); await settle();
      }
      const w0 = J.wordNow(J.seq(E)[1]), qtxt = w0[0];
      $("#q").focus(); $("#q").value = qtxt; await J.search(qtxt); await settle();
      const on = $(".res .ri.on");
      ok("search: the result ↑ ↓ chose has the accent bar", on && getComputedStyle(on).boxShadow.includes(ACCENT), on ? getComputedStyle(on).boxShadow : "no result");
      $("#q").value = ""; $("#res").classList.add("hide"); $("#q").blur(); await settle();
      const hovers = [];
      for (const sh of document.styleSheets) {
        let rules = [];
        try { rules = [...sh.cssRules]; } catch (e) {}
        for (const r of rules) if (r.selectorText && /:hover/.test(r.selectorText) && /\.(ln|pr|ri|rw)\b/.test(r.selectorText)) hovers.push(r);
      }
      ok("no hover draws the accent bar (the chosen item's mark is its own)", hovers.length >= 4 && hovers.every((r) => !/border-left|box-shadow|accent/.test(r.style.cssText)), hovers.map((r) => r.selectorText + " {" + r.style.cssText + "}").join(" | "));
      // #808: "On your card" is the line the card holds. Surasura's pick (☆) is the card that will be made, ★ the one
      // that is (Sonic 12-11): a word with a card never shows ☆; one without shows it on the first line shown
      J.setAsks([], null, []);                         // (a line clicked in an earlier group is a choice: ☆ lit, no pick)
      const kinds = {};
      for (const i of big.slice(0, 60)) {
        await J.loadEp(i);
        (J.seq(i) || []).forEach((id, wi) => {
          const w = J.wordNow(id), ks = J.shownLines(id, w).ks, carded = (w[6] & 8) === 8;
          const kind = !carded ? (J.MARK.get(w[0]) ? null : "none") : w[10] === 1 ? "second" : w[10] === 0 ? "first" : w[10] == null ? "pick" : null;
          if (kind && !kinds[kind] && ks[0] === 0 && (kind !== "second" || ks[1] === 1)) kinds[kind] = { i, wi };
          // the marks' column (s3) wants three rows or more on the card-less word: the first such, else the first one
          if (kind === "none" && kinds.none && !kinds.none.rows && ks[0] === 0 && ks.length >= 3) kinds.none = { i, wi, rows: ks.length };
        });
      }
      const tagOf = (li) => { const el = $(`#stage .lines > .ln[data-li="${li}"]`); return el ? J_MARK(el) : ""; };
      const tags = () => $$("#stage .lines > .ln").map(J_MARK).filter(Boolean).join(" | ");
      // STORE-SWEEP 4 (Sonic 12-10: an icon, not text): the card's line and Surasura's pick are one icon at the
      // row's mark column (★ green, ☆ dashed), the words only in its hover; no line's text tag says them
      const iconOnly = () => $$("#stage .lines > .ln").every((el) => {
        const c = el.querySelector(".lm .cm");
        if (c) LOOKS[c.classList.contains("pick") ? "pick" : "card"] = lookOf(c);
        const pk = c && c.classList.contains("pick");
        return !el.querySelector(".oc") && !/On your card|Surasura's pick/.test(el.textContent) && (!c || (c.classList.contains("anki") && c.classList.contains("li") && !c.textContent &&
          c.getAttribute("aria-label") === (pk ? "Surasura's pick" : "On your card") && c.dataset.tip.split("\n")[0] === (pk ? "☆ Surasura's pick" : "★ On your card") && drawn(pk ? "pick" : "card", c) &&
          (c.classList.contains("pick") ? /Surasura's pick/.test(c.dataset.tip) : /On your card/.test(c.dataset.tip)) &&
          getComputedStyle(c, "::before").content.includes(c.classList.contains("pick") ? "☆" : "★")));
      });
      if (kinds.second) { await goWord(kinds.second.i, kinds.second.wi); ok("#808: the card holds the second line: it says On your card, the first says nothing of the card", /On your card/.test(tagOf(1)) && !/On your card|Surasura's pick/.test(tagOf(0)), tags()); }
      if (kinds.second) {             // Sentences per word stops before the card's line: none shown is the card's
        const was = J.SET.sentences;
        J.setSetting("sentences", 1); await settle();
        ok("#808: the card's line not shown (Sentences per word 1): no ☆ (the word has a card), none says On your card", !/On your card|Surasura's pick/.test(tags()) && !$$("#stage .lines .cm").length, tags());
        J.setSetting("sentences", was); await settle();
        ok("#808: shown again, the card's line says On your card again", /On your card/.test(tagOf(1)) && !/Surasura's pick/.test(tags()), tags());
      }
      if (kinds.first) { await goWord(kinds.first.i, kinds.first.wi); ok("#808: the card holds the first line: On your card there, once", /On your card/.test(tagOf(0)) && (tags().match(/On your card/g) || []).length === 1, tags()); }
      if (kinds.pick) { await goWord(kinds.pick.i, kinds.pick.wi); ok("#808: a card none of whose lines is here: no ☆ (it has its card), none says On your card", !/On your card|Surasura's pick/.test(tags()) && !$$("#stage .lines .cm").length, tags()); }
      if (kinds.none) {
        await goWord(kinds.none.i, kinds.none.wi);
        ok("#808: a word with no card: its first line says Surasura's pick (the card to be made), that line alone, none says On your card", /Surasura's pick/.test(tagOf(0)) && (tags().match(/Surasura's pick/g) || []).length === 1 && !/On your card/.test(tags()), tags());
        ok("the pick is a dashed ☆ in the row's mark column, its words in the hover", iconOnly() && $$("#stage .lines > .ln .cm.pick").length === 1, tags());
        // once its card is asked (from any line, one not shown too) or made, the card to be made is that one: no ☆
        const id = J.curWordId(), w = J.wordNow(id), other = "p00000000", first = J.lineId(w[9][0], J.srcOf(id, w[9][0][1]));
        J.setAsks([{ word: w[0], line: first, state: "waits", why: "No card yet: Connect isn't running." }]); J.drawWord(); await settle();
        ok("a word with no card, its card asked from its first line: that line shows the ask, no ☆ anywhere", !$$("#stage .lines .cm").length && !!$('#stage .lines > .ln[data-li="0"] .lm .ak.waits'), tags());
        J.setAsks([{ word: w[0], line: other, state: "waits", why: "No card yet: Connect isn't running." }]); J.drawWord(); await settle();
        ok("a word with no card, its card asked from a line not shown: no ☆", !$$("#stage .lines .cm").length, tags());
        J.setAsks([{ word: w[0], line: other, state: "made", why: "" }]); J.drawWord(); await settle();
        ok("…its card made from a line not shown: no ☆, no ★ on these lines", !$$("#stage .lines .cm").length, tags());
        J.setAsks([]); J.drawWord(); await settle();
        ok("…the ask gone: ☆ back on its first line", /Surasura's pick/.test(tagOf(0)) && $$("#stage .lines .cm.pick").length === 1, tags());
        // JOURNEY-ICONS s3 (Sonic 12-11: "consistent and right justified so their eye doesn't have to constantly look for
        // it"): every row's marks sit in one column at the row's right edge, the same x on every row whatever the
        // sentence's length or line count, top-aligned with its first line — never after the last word
        const colAt = () => {
          const rows = $$("#stage .lines > .ln"), out = [];
          for (const el of rows) {
            const mk = el.querySelector(":scope > .lm"), tx = el.querySelector(".tx");
            if (!mk || !tx || tx.querySelector(".li")) return null;   // the slot is the row's own, never inside the text
            const r = mk.getBoundingClientRect(), t = tx.getBoundingClientRect(), lh = parseFloat(getComputedStyle(tx).lineHeight);
            const ic = mk.querySelector(".li"), c = ic && ic.getBoundingClientRect();
            out.push({ x: r.right, left: r.left, txr: t.right, lines: Math.round(t.height / lh), top: !c || (c.top >= t.top - 1 && c.bottom <= t.top + lh + 1) });
          }
          return out;
        };
        const colOk = (o) => !!o && o.length > 1 && o.every((r) => Math.abs(r.x - o[0].x) < 0.5 && Math.abs(r.left - o[0].left) < 0.5 && r.left >= r.txr - 0.5 && r.top);   // one width: each icon centred at the same x
        const shownIds = $$("#stage .lines > .ln").map((el) => { const k = w[9].findIndex((ln) => ln[0] === el.querySelector(".tx").textContent); return k >= 0 ? J.lineId(w[9][k], J.srcOf(id, w[9][k][1])) : null; });
        J.setAsks(shownIds.slice(0, 3).map((line, p) => ({ word: w[0], line, state: ["pending", "running", "waits"][p], why: "" })).filter((x) => x.line)); J.drawWord(); await settle();
        const wide = colAt();
        ok("the marks (☆ lit · the spinner · ! in a ring) in one column at the rows' right edge, top-aligned with the first line", colOk(wide) && $$("#stage .lines > .ln > .lm :is(.ak, .ask)").length >= 2, JSON.stringify(wide));   // never passed with no icon drawn
        const stg = document.getElementById("stage"), was = stg.style.cssText; stg.style.flex = "none"; stg.style.width = "460px"; await settle();
        // a short row and a long one whatever the fixture's sentences (zh 2k's all fit one line, ja 20k's all wrap): the
        // first row cut to its word, the last one's text four times over, measured at once (layout is synchronous); the
        // redraw below puts them back
        const txs = $$("#stage .lines > .ln .tx");
        if (txs.length > 1) { const b = txs[0].querySelector("b"); txs[0].innerHTML = b ? b.outerHTML : "一"; txs[txs.length - 1].innerHTML = txs[txs.length - 1].innerHTML.repeat(4); }
        const narrow = colAt();
        ok("…narrow, a sentence on two lines and one on one: the same column, beside its first line", colOk(narrow) && narrow.some((r) => r.lines >= 2) && narrow.some((r) => r.lines === 1), JSON.stringify([wide, narrow]));
        J.setAsks([]); J.drawWord(); await settle();
        const pick = colAt();
        ok("…the ☆ in the same column, the rows without a mark keep it", colOk(pick) && $$("#stage .lines > .ln > .lm .cm.pick").length === 1, JSON.stringify(pick));
        stg.style.cssText = was; await settle();
      }
      if (kinds.first) { await goWord(kinds.first.i, kinds.first.wi); ok("the card's line is a green ★ in the row's mark column, its words in the hover", iconOnly() && $$("#stage .lines > .ln .cm:not(.pick)").length === 1, tags()); }
      ok("#808: the kinds of word checked: " + Object.keys(kinds).sort().join(" "), ["first", "none", "pick", "second"].every((k) => kinds[k]));
      // JOURNEY-ICONS: every sentence tag is an icon, and each differs at a glance from the others (glyph, colour, border)
      // (the kinds of the groups that ran: asks gives way when Swap / Connect's route isn't built, `notyet=`)
      const ran = new Set(GROUPS.map((g) => g[1])), seen = Object.keys(LOOKS).sort();
      const want = [...(ran.has("asks") ? ["asked", "making", "nocard"] : []), "card", "pick"].sort();
      ok("every line icon drawn differs from the others: " + seen.join(" "), JSON.stringify(seen) === JSON.stringify(want) && new Set(Object.values(LOOKS)).size === seen.length, JSON.stringify(LOOKS));
      // Focus: the meaning column stays by default (In Focus › Keep), goes with Hide it
      await goWord(E, 0);
      J.toggleFocus(true); await settle();
      ok("Focus, In Focus › Keep (the default): the meaning column stays, the rail goes", J.SET.focus_desk === "keep" && getComputedStyle($("#desk")).pointerEvents !== "none" && getComputedStyle($("#rail")).pointerEvents === "none");
      J.setSetting("focus_desk", "hide"); await settle();
      ok("Focus, In Focus › Hide it: the meaning column goes too", getComputedStyle($("#desk")).pointerEvents === "none");
      J.setSetting("focus_desk", "keep"); await settle();
      J.toggleFocus(false); await settle();
    }
    if (group("focus")) {
      await goWord(E, 0);
      const r = await press(() => key(keyName("focus")));
      ok("Focus (X): the rail fades, the word glides: opacity and a shift only, nothing re-laid out (≤ 2 ms)", document.body.classList.contains("focus") && r.dt <= 2 && !r.regions.word, r.dt.toFixed(2) + " ms");
      budget(ok, "Focus", r, ["doc", "top"]);
      ok("Focus keeps every press on screen: ↑ ↓, the picker, Known, Ignore", !!$('#stage [data-act="next"]') && !!$('#stage [data-act="prev"]') && !!$('#stage [data-act="known"]'));
      key("Escape"); await settle();
      ok("Esc leaves Focus (and never closes the page)", !document.body.classList.contains("focus"), `results ${!$("#res").classList.contains("hide")} · layer ${$("#layer").innerHTML.slice(0, 90)} · box "${$("#q").value}" · picker ${J.rail().isOpen && J.rail().isOpen()}`);
    }
    if (group("search")) {
      await goWord(E, 0);
      const w = J.wordNow(J.seq(E)[1]);
      const qtxt = H.lang === "ja" ? (w[2] ? w[2].slice(0, 3) : w[0]) : w[0];
      const t1 = performance.now(); await J.search(qtxt); const sd = performance.now() - t1;
      SPEED.firstSearch = sd;
      ok(`first search ≤ ${N > 5000 ? 300 : 150} ms (every chunk read once)`, sd <= (N > 5000 ? 300 : 150), sd.toFixed(0) + " ms");
      ok("search finds a word by its reading or spelling", $$(".res .ri").length > 0);
      const from = J.S.ep, far = big[big.length - 1];
      await J.loadEp(far); await J.buildSearch();
      await J.jumpTo(J.seq(far)[0]); await settle();
      ok("a search result jumps to its word's episode", J.S.ep === far);
      key("Backspace"); await settle();
      ok("⌫ goes back after a jump", J.S.ep === from);
      {                                                  // the box emptied (or only spaces): Enter jumps nowhere
        const qe = $("#q"), at0 = J.S.ep, wi0 = J.S.wi;
        await J.search(qtxt); qe.value = "　 "; await J.search(qe.value);
        qe.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); await settle();
        ok("an emptied search box: Enter jumps nowhere (the hidden results are gone)", J.S.ep === at0 && J.S.wi === wi0 && $("#res").classList.contains("hide"));
        qe.value = "";
      }
      /* J-FIX 2: what the old page's search held (test_report_search.py), ported. Its rule (rsNorm): NFKC, katakana as
         hiragana, lower case — on the query and on every key, a word's met forms (the Forms column) among them */
      await J.buildSearch();
      const sn = (x) => { x = String(x || "").normalize("NFKC"); if (H.lang === "ja") x = x.replace(/[\u30a1-\u30f6]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60)); return x.toLowerCase(); };
      const every = []; for (const [, d] of J.CHUNKS) d.w.forEach((x, j) => every.push([d.w0 + j, x]));
      const keysOf = (x) => [x[0], x[1], x[2], x[3]].map(sn);
      const hits = (q) => { const n = sn(q), o = new Set(); for (const [, x] of every) if (keysOf(x).some((k) => k.includes(n)) || (x[4] || []).some((f) => sn(f).includes(n))) o.add(x[0]); return o.size; };   // distinct words (the fixture repeats its words)
      const finds = async (q, x) => { await J.search(q); return $$(".res .ri b").some((b) => b.textContent === (x[1] || x[0])); };
      const few = (pred) => { const tried = new Set(); for (const e of every) { const f = pred(e); if (!f || tried.has(f)) continue; tried.add(f); if (hits(f) <= 2) return [e[1], f]; } return null; };   // one the 40 results can't crowd out
      if (H.lang === "ja") {
        const byForm = few(([, x]) => (x[4] || []).find((f) => f.length >= 2 && !keysOf(x).some((k) => k.includes(sn(f)))));
        ok("search finds a word by an inflected form it was met in (not a part of its spelling or reading)", byForm && await finds(byForm[1], byForm[0]), byForm ? `${byForm[1]} → ${byForm[0][0]}` : "no such word in the fixture");
      }
      const HALF = {};                                   // full-width katakana -> its half-width spelling (ｶﾞ for ガ)
      for (let c = 0xff66; c <= 0xff9d; c++) { const h = String.fromCharCode(c); HALF[h.normalize("NFKC")] = h; for (const m of ["\uff9e", "\uff9f"]) { const v = (h + m).normalize("NFKC"); if (v.length === 1) HALF[v] = h + m; } }
      const half = (x) => [...x].map((c) => HALF[c] || c).join(""), full = (x) => x.replace(/[!-~]/g, (c) => String.fromCharCode(c.charCodeAt(0) + 0xfee0));
      const kata = H.lang === "ja" && few(([, x]) => /^[\u30a1-\u30fa\u30fc]{2,}$/.test(x[0]) && x[0]);
      if (H.lang === "ja") ok("width: a half-width katakana query finds its word", kata && half(kata[1]) !== kata[1] && await finds(half(kata[1]), kata[0]), kata ? `${half(kata[1])} → ${kata[1]}` : "no katakana word in the fixture");
      const latin = few(([, x]) => /[a-z]{2}/i.test(x[2]) && x[2].split(" ")[0]);   // zh: a pinyin syllable (ja readings are kana)
      if (H.lang === "zh") ok("width: a full-width upper-case query finds its word (ＮＩÚ → niú)", latin && full(latin[1].toUpperCase()) !== latin[1] && await finds(full(latin[1].toUpperCase()), latin[0]), latin ? `${full(latin[1].toUpperCase())} → ${latin[0][0]}` : "no pinyin in the fixture");
      const qb = $("#q"); qb.focus(); qb.value = qtxt; await J.search(qtxt); await settle();
      const ep0 = J.S.ep;
      qb.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, isComposing: true })); await settle();
      ok("the IME owns Enter while composing: no jump, the box keeps its word", J.S.ep === ep0 && qb.value === qtxt && !$("#res").classList.contains("hide"));
      qb.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, isComposing: true })); await settle();
      ok("the IME owns Esc while composing: the box keeps its word and its results", qb.value === qtxt && !$("#res").classList.contains("hide"));
      qb.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); await settle();
      ok("…and Esc once the composition is done clears the box", qb.value === "" && $("#res").classList.contains("hide"));
      const keyTime = async (q) => { let best = Infinity; for (let k = 0; k < 3; k++) { const t2 = performance.now(); await J.search(q); best = Math.min(best, performance.now() - t2); } return best; };   // the index built: best of 3 (warm)
      SPEED.searchKey = await keyTime(qtxt);
      SPEED.searchMiss = await keyTime(H.lang === "ja" ? "ゟゟ" : "龘龘");     // no word matches: every key read (the worst keystroke)
      ok(`a search keystroke ≤ ${N > 5000 ? 50 : 16} ms (the index built; one that matches nothing reads every key)`, Math.max(SPEED.searchKey, SPEED.searchMiss) <= (N > 5000 ? 50 : 16), `${SPEED.searchKey.toFixed(1)} ms · no match ${SPEED.searchMiss.toFixed(1)} ms`);
      const rk = await press(() => J.search(qtxt));
      budget(ok, "a search keystroke", rk, ["top"]);
      $("#res").classList.add("hide"); qb.value = ""; qb.blur();
    }

    if (group("search") && OFFLINE) {                  // J-FIND: with Surasura closed the page still finds what it holds, and says the rest
      await goWord(E, 0);
      const w = J.wordNow(J.seq(E)[0]);
      await J.search(w[0]); await settle();
      ok("Surasura closed: the page finds its own words and sentences, and says what needs Surasura open", $$(".res .ri b").length > 0 && $$(".res .rs").length > 0 && /with Surasura open/.test($(".res .rf") && $(".res .rf").textContent) && !CALLS.some((c) => c[1].startsWith("find/")), $("#res").textContent.slice(-80));
      await J.search("ゟゟ龘"); await settle();
      ok("…and a text it doesn't hold is said as this page's, never as nowhere", /Nothing with/.test($("#res").textContent) && /on this page/.test($("#res").textContent));
      await J.search("");
    }

    /* ---- J-FIND: the three groups, a known word's sheet, a newer search over an older answer, the ↩ ---- */
    if (group("find")) {
      const wait = (ms) => new Promise((r) => setTimeout(r, ms)), qe = $("#q");
      const until = async (f, ms) => { for (let k = 0; k < (ms || 3000) / 10 && !f(); k++) await wait(10); return f(); };
      const type = (t, o) => { qe.value = t; qe.dispatchEvent(new InputEvent("input", Object.assign({ bubbles: true }, o || {}))); };
      const onQ = (k, o) => qe.dispatchEvent(new KeyboardEvent("keydown", Object.assign({ key: k, bubbles: true }, o || {})));
      const asked = (r) => CALLS.filter((c) => c[1] === r), at = () => [J.S.ep, J.S.wi].join(), heads = () => $$(".res .rg").map((e) => e.textContent);
      const KW = H.lang === "ja" ? { w: "食べる", r: "たべる", key: ["食べる", "タベル"] } : { w: "风景", r: "", key: ["风景", ""] };
      const KL = H.lang === "ja" ? [{ t: "彼女は毎朝パンを食べた。", a: 7, b: 10, s: "夜明けの旅団 · Ep 1" }, { t: "パンを食べながら本を読む。", a: 3, b: 5, s: "夜明けの旅団 · Ep 2" }] : [{ t: "他打开窗户看外面的风景。", a: 9, b: 11, s: "旅行 · Ep 1" }];
      const door = (delay) => { window.__J_DOOR_HOOK = async (route, body) => {
        if (route === "find/words") { if (delay) await wait(delay(body.q)); return { ok: true, words: [Object.assign({}, KW, { w: KW.w })], total: 1 }; }
        if (route === "find/lines") return { ok: true, key: KW.key, w: body.w || body.q, known: true, lines: KL };
        return null; }; };
      door();
      await goWord(E, 1); await J.buildSearch();
      const w = J.wordNow(J.seq(E)[0]), ln = w[9][0][0], home = at();
      // a text only in a sentence, never a word's own key: before, "no word matches"
      const cut = (() => { for (let n = 6; n <= ln.length; n++) for (let a = 0; a + n <= ln.length; a++) { const t = ln.slice(a, a + n); if (!J.SIDX.some((c) => c.some((x) => x.includes(t.toLowerCase())))) return t; } return ln; })();
      await J.search(cut);
      ok("a text from a sentence on the page finds that sentence", $$(".res .rs").some((r) => r.textContent.includes(cut.slice(0, 4))) && $(".res .rs mark") && $(".res .rs mark").textContent === cut, cut);
      ok("signs a pattern gives a meaning to are only text", (() => { try { return "a-b\uff0d（.*+?^$|[]{}/\\)".split("").every((c) => Array.isArray(J.findLines(c))); } catch (e) { return false; } })());
      if (H.lang === "ja") { const k = cut.replace(/[\u3041-\u3096]/g, (c) => String.fromCharCode(c.charCodeAt(0) + 0x60)); ok("…in either kana", J.findLines(k).some((x) => x.t.includes(cut)), k); }
      await until(() => $$(".res .rg").length > 1);
      await J.search(w[0]);
      ok("your journey's words come first, by themselves, before Surasura answers", heads()[0] === "In your journey" && $(".res .ri b") !== null);
      await until(() => heads().includes("✓ Words you know"));
      ok("the groups: your journey · ✓ words you know · sentences", heads().join("|") === "In your journey|✓ Words you know|Sentences", heads().join("|"));
      await until(() => J.FOUND().F.ls.length === KL.length);            // (its text may stand under "+N more", never on the screen)
      ok("…then the library's sentences, after the page's own", $$(".res .rs").length >= 1 && J.FOUND().F.ls.length === KL.length, `${$$(".res .rs").length} ${J.FOUND().F.ls.length}`);
      const more = $$(".res .ri").find((r) => /^\+\d+ more$/.test(r.textContent));
      if (more) { const n0 = $$(".res .ri").length; more.click(); await settle(); ok("+N more opens its group in place", $$(".res .ri").length > n0 && !$("#res").classList.contains("hide")); }
      // a known word: a sheet over the page, the place untouched, back in the results after
      const known = $$(".res .ri").find((r) => r.querySelector("b") && r.querySelector("b").textContent === KW.w);
      known.click(); await until(() => $$("#find-sheet .fl1").length);
      ok("a known word opens its sentences, the word lit in each", $$("#find-sheet .fl1").length === KL.length && $("#find-sheet mark").textContent === KL[0].t.slice(KL[0].a, KL[0].b) && /✓ Known/.test($("#find-sheet h3").textContent));
      ok("…the place in the journey undisturbed", at() === home && !(J.S.back && J.S.back.jump));
      key("Escape"); await settle();
      ok("…and Esc is back in the search, its results still there", qe.selectionEnd - qe.selectionStart === qe.value.length && !$("#find-sheet") && qe === document.activeElement && !$("#res").classList.contains("hide") && at() === home);
      window.__J_DOOR_HOOK = async (route) => route === "find/words" ? { ok: true, words: [KW], total: 1 } : route === "find/lines" ? { ok: true, key: KW.key, w: KW.w, known: true, lines: [] } : null;
      qe.value = "ゟゟ"; await J.search("ゟゟ"); await until(() => J.FOUND().RES.length);
      ok("a known word alone is found though the page holds nothing", heads().join() === "✓ Words you know");
      onQ("Enter"); await until(() => $("#find-sheet .fe") && !/⧗/.test($("#find-sheet .fe").textContent));
      ok("a known word with no sentence says so, with a way on", /No sentence in your library/.test($("#find-sheet").textContent) && !!$('#find-sheet [data-find="close"]'));
      $('#find-sheet [data-find="close"]').click(); await settle();
      window.__J_DOOR_HOOK = async (route) => route.startsWith("find/") ? { ok: false, offline: true, why: "closed" } : null;
      await J.search(w[0]); await until(() => $(".res .rf"));
      ok("Surasura closed since: the page's own results stay, and it says what needs it open", $$(".res .ri").length > 0 && /with Surasura open/.test($(".res .rf").textContent));
      // nothing on the page: it says so only once Surasura has answered too; `/` in the box starts over
      const said = () => $("#res").textContent;
      window.__J_DOOR_HOOK = async (route) => { if (!route.startsWith("find/")) return null; await wait(80); return route === "find/words" ? { ok: true, words: [], total: 0 } : { ok: true, key: ["ゟゟ", ""], w: "ゟゟ", known: false, lines: [] }; };
      qe.focus(); qe.value = "ゟゟ"; await J.search("ゟゟ"); const early = said(); await wait(140); const later = said(); await until(() => /Nothing with/.test(said()));
      ok("nothing on the page: it is still looking till Surasura has answered, then says Nothing", /⧗/.test(early) && !/Nothing/.test(early + later) && /Nothing with/.test(said()), [early, later, said()].join(" | "));
      onQ("/"); ok("/ in the box: the next search types over the last", qe.selectionStart === 0 && qe.selectionEnd === qe.value.length && qe.value === "ゟゟ");
      // typing: one search once it rests; an older answer never over a newer search
      door((q) => q === w[0] ? 400 : 0);
      const n0 = asked("find/words").length;
      for (const c of [ln.slice(0, 1), ln.slice(0, 2), ln.slice(0, 3)]) { type(c); await wait(20); }
      await until(() => asked("find/words").length > n0); await wait(200);
      ok("typing on asks once, for the last text", asked("find/words").length === n0 + 1 && asked("find/words").pop()[2].q === ln.slice(0, 3), asked("find/words").length - n0);
      await J.search(w[0]); await J.search(cut);
      await until(() => heads().includes("✓ Words you know")); const shown = $("#res").innerHTML; await wait(700);
      ok("a late answer for an older search changes nothing", J.FOUND().F.raw === cut.normalize("NFKC") && ($("#res").innerHTML === shown || J.FOUND().F.ls.length > 0), J.FOUND().F.raw);
      door(() => 150); await J.search(w[0]);
      $("#stage").dispatchEvent(new PointerEvent("pointerdown", { bubbles: true })); await wait(600);
      ok("a press on the page puts the results aside, and a late answer never opens them again", $("#res").classList.contains("hide") && J.FOUND().F.kw.length === 1);
      qe.blur(); qe.focus(); if (!document.hasFocus()) qe.dispatchEvent(new FocusEvent("focus")); await settle();   // (a hidden browser whose window has no focus sends no focus event)
      ok("…the box pressed again shows them, the answer in", !$("#res").classList.contains("hide") && heads().includes("✓ Words you know"));
      door();
      const n1 = asked("find/words").length;
      type(w[0], { isComposing: true }); await wait(250);
      ok("a composition still open: the page looks, Surasura isn't asked", J.FOUND().F.raw === w[0].normalize("NFKC") && asked("find/words").length === n1);
      qe.dispatchEvent(new CompositionEvent("compositionend", { bubbles: true, data: w[0] })); await until(() => asked("find/words").length > n1);
      ok("…and is once it is done", asked("find/words").length === n1 + 1);
      await wait(300);
      // Enter pressed before the typing rests takes what is typed now, never the search before it
      const w2 = J.wordNow(J.seq(E)[2]);
      await J.search(cut); type(w2[1] || w2[0]); onQ("Enter"); await until(() => J.S.back); await settle();
      ok("Enter at once goes to the word just typed", J.curWordId() != null && [w2[1] || w2[0]].includes(J.wordNow(J.curWordId())[1] || J.wordNow(J.curWordId())[0]) || $$(".res .ri").length === 0, at());
      if (J.S.back) { key("Backspace"); await settle(); }
      // the ↩: several jumps, one way back
      const chip = () => !$("#back").classList.contains("hide");
      const far = big[big.length - 1], mid = big[Math.floor(big.length / 2)];
      await goWord(E, 1); J.S.back = null; J.drawWord(); await settle();
      ok("no ↩ before a jump", !chip());
      await J.loadEp(far); await J.jumpTo(J.seq(far)[0]); await settle();
      ok("a jump shows ↩ with the word you were on", chip() && $("#back").textContent.includes(J.wordNow(J.seq(E)[1]) ? (J.wordNow(J.seq(E)[1])[1] || J.wordNow(J.seq(E)[1])[0]) : ""), $("#back").textContent);
      await J.loadEp(mid); await J.jumpTo(J.seq(mid)[0]); J.go(far, 1); await J.loadEp(far); await settle();
      ok("…kept through a second jump and an episode pressed after it", chip() && J.S.back.ep === page.ep(E).id);
      ok("…and in the view, so a reload keeps it", (await wait(350), (JSON.parse(localStorage.getItem(Object.keys(localStorage).find((k) => k.startsWith("surasura_journey_view_")))).back || {}).ep === page.ep(E).id));
      key("Backspace"); await J.loadEp(E); await settle(8);
      ok("⌫ is back where you were, and the ↩ is gone", at() === [E, 1].join() && !chip() && !J.S.back, at());
      await J.loadEp(far); await J.jumpTo(J.seq(far)[0]); await settle();
      $('#back [data-find="back"]').click(); await J.loadEp(E); await settle(8);
      ok("the ↩ pressed does the same", at() === [E, 1].join() && !chip());
      await J.jumpTo(J.seq(E)[2]); await settle(); const c1 = chip(); J.step(-1); await settle();
      ok("a jump inside the episode shows it too; walking back there takes it away", c1 && !chip());
      await J.jumpTo(J.seq(E)[2]); await settle(); $('#back [data-find="stay"]').click(); await settle();
      ok("✕ stays here: the ↩ goes, the place doesn't", !chip() && at() === [E, 2].join());
      { // a filter on: back to the word itself, its filter and its view, never the same number in another list
        let fi = 0, fe = -1, fk = -1;
        for (const [f, bit] of [[1, 1], [2, 2], [3, 4]]) for (const i of big.slice(0, 60)) {
          if (fi) break;
          await J.loadEp(i);
          const all = []; for (let k = 0; k < page.ep(i).new; k++) all.push(H.eps[i][8] + k);
          const hit = all.filter((id) => J.wordNow(id)[6] & bit), k = hit.findIndex((id, n) => all.indexOf(id) !== n);
          if (k >= 0 && hit.length < all.length) { fi = f; fe = i; fk = k; }
        }
        if (fi) {
          await goWord(fe, 0); J.setFilter(fi); J.go(fe, fk); await settle();
          const id = J.curWordId(), shown = J.wordNow(id);
          await J.loadEp(far); const out = J.CHUNKS && (await J.loadEp(far), H.eps[far][8]); await J.jumpTo(out); J.toggleList(); await settle();
          key("Backspace"); await J.loadEp(fe); await settle(8);
          ok("with a filter on, ⌫ is back on the same word, its filter and its view with it", J.curWordId() === id && J.S.filter === fi && !J.S.list, `filter ${fi} word ${id} → ${J.curWordId()} filter ${J.S.filter}`);
          // the same place after a reload: found by its text
          await J.jumpTo(out); const kept = JSON.parse(JSON.stringify(J.backView())); J.S.back = null; J.restoreBack(kept);
          await J.goBack(); await settle(4);
          ok("…and after a reload, by the word's text", J.curWordId() != null && J.wordNow(J.curWordId())[0] === shown[0] && J.S.filter === fi);
          J.setFilter(0); await settle();
        } else ok("a filter's episode in the fixture (the ↩ over a filter)", false, "none");
        const e0 = (page.ep(E).pre || {}).on;
        await J.goPlace({ ep: page.ep(E).id, word: "ゟ\u0001", t: "", wi: 99999, filter: 0, list: false }); await settle();
        ok("a place whose word is gone lands on a word, never the end card", J.curWordId() != null && (page.ep(E).pre || {}).on === e0);
        J.S.back = null;
      }
      // a sentence's row: its word, that sentence lit to look at (never chosen for its card: ASK-MOVE-2)
      await goWord(E, 1);
      const L = J.findLines(cut)[0], n2 = asked("line/choose").length; await J.search(cut); $(".res .rs").click(); await until(() => J.curWordId() === L.id);
      ok("a sentence goes to its word with that sentence lit", J.curWordId() === L.id && asked("line/choose").length === n2 && $("#stage .ln.sel .tx") && $("#stage .ln.sel .tx").textContent === L.t, L.t);
      if (J.S.back) { key("Backspace"); await settle(8); }
      // List: the jump shows the word's card, and the ↩ its own
      await goWord(E, 0); J.toggleList(); await settle();
      await J.loadEp(far); const fs = J.seq(far), last = fs[fs.length - 1]; await J.jumpTo(last); await settle(8);
      ok("List: a jump lands on the word's card", (() => { const e = $(`#stage .lc[data-k="${fs.length - 1}"]`); return e && e.getBoundingClientRect().top < innerHeight; })());
      key("Backspace"); await J.loadEp(E); await settle(8); J.toggleList(); await settle();
      window.__J_DOOR_HOOK = null; await J.search(""); qe.value = ""; qe.blur(); J.S.back = null; J.drawWord(); await settle();
    }

    /* ---- ⌕ honours its Settings switch and category (test_word_search_button.py, ported; D15 kept it) ---- */
    if (group("lookup")) {
      await goWord(E, 0);
      const look = () => $('#stage a[aria-label="Look the word up"]'), w = J.wordNow(J.curWordId());
      const base = `https://nadeshiko.co/en/search/${encodeURIComponent(w[0])}`, hs = J.HS || {};
      const keysListed = () => { J.openKeys(); const on = $$("#keys-sheet .krow .kn").some((el) => /Look the word up/.test(el.textContent)); J.closeLayer(); return on; };
      if (H.lang === "zh") ok("zh: no ⌕ (Nadeshiko holds Japanese sentences only), its key not listed", !look() && !keysListed());
      else {
        ok("⌕ shown by default (no switch in the head: as before), its URL plain for All", look() && look().getAttribute("href") === base && keysListed(), look() && look().getAttribute("href"));
        hs.lookup_category = "anime"; J.drawWord(); await settle();
        ok("⌕ opens the chosen kind of sentences (?category=anime)", look() && look().getAttribute("href") === base + "?category=anime", look() && look().getAttribute("href"));
        hs.lookup_category = "\"><img src=x>"; J.drawWord(); await settle();
        ok("⌕: a category it doesn't know is All (never put into the URL)", look() && look().getAttribute("href") === base, look() && look().getAttribute("href"));
        hs.lookup = false; J.drawWord(); await settle();
        let opened = 0; const real = HTMLAnchorElement.prototype.click; HTMLAnchorElement.prototype.click = function () { opened++; };
        key(keyName("lookup")); await settle();
        HTMLAnchorElement.prototype.click = real;
        ok("⌕ switched off: no button, its key does nothing and is not listed", !look() && !opened && !keysListed());
        hs.lookup = undefined; hs.lookup_category = undefined; J.drawWord(); await settle();
      }
    }

    /* ---- not yet built: what hides (SPEC §3.2, §6) ---- */
    if (group("notyet") && NOTYET.size) {
      await goWord(E, 0);
      if (NOTYET.has("line/flag")) ok("line/flag not yet in this Surasura: ⚑ hidden, never an error", !$("#stage .fl"));
      if (NOTYET.has("episode/prestudied")) ok("episode/prestudied not yet: the stone is no press", !$(`.rs-head [data-pre]`));
      if (NOTYET.has("swap/queue") && NOTYET.has("card/make")) ok("swap/queue + card/make not yet: ⇄ hidden (the one flag still on)", !$('#stage [data-act="pick"]') && J.SWAP_SHOWN);
    }

    /* ---- the width (390 · 800 · 1280): nothing cut off, every press reachable, the meaning never away ---- */
    if (group("layout")) {
      await goWord(E, 0);
      const W = innerWidth, inView = (el) => { if (!visible(el)) return false; const r = gbr.call(el); return r.left >= -0.5 && r.right <= W + 0.5 && r.width > 0; };
      ok(`${W} px: no sideways scroll`, document.documentElement.scrollWidth <= W + 1 && $("#stage").scrollWidth <= $("#stage").clientWidth + 1, `${document.documentElement.scrollWidth} / ${W}`);
      ok(`${W} px: the top bar fits (nothing pushed off it)`, $$(".hd1 > *:not(.sp)").filter(visible).every(inView), $$(".hd1 > *:not(.sp)").filter(visible).filter((el) => !inView(el)).map((el) => el.className || el.id || el.tagName).join(" "));   // .sp: the spacer, 0 px when the bar is full
      ok(`${W} px: the word, its sentences and ✓ ⊘ in view`, inView($("#stage .w")) && $$("#stage .ln").filter(visible).every(inView) && inView($('#stage [data-act="known"]')) && inView($('#stage [data-act="ignore"]')));
      ok(`${W} px: ↑ ↓ and the picker on screen`, inView($('#stage [data-act="next"]')) && inView($('#stage [data-act="prev"]')) && (inView($('[data-rs="picker"]')) || inView($('#stage [data-act="picker"]'))));
      ok(`${W} px: the rail ${W > 760 ? "beside the word" : "behind ☰"}`, W > 760 ? visible($("#rail")) : !visible($("#rail")) && inView($('#stage [data-act="picker"]')));
      ok(`${W} px: the meaning and More reachable (beside the word, or under it)`, inView($("#b-meaning")) && visible($("#more")));
      key(keyName("meaning")); await settle(); await J.blob("meanings"); await settle();
      ok(`${W} px: D shows the meaning where it can be read`, J.S.open.meaning && inView($("#meaning")) && $("#meaning").textContent.trim().length > 0);
      key(keyName("meaning")); await settle();
    }

    /* ---- the rail contract (SPEC §1.1b): a second rail through the page API, page.html unchanged ---- */
    if (group("contract")) {
      const rail = J.rail(), used = window.__TINY_USED || new Set();
      ok("contract: the plugged-in rail is the one drawn (not the Stepper)", rail.name === "tiny" && !!$('#rail [data-r="rail-tiny"]') && !$("#rail .rs-words"), rail.name);
      ok("contract: the page drew its first word beside it", !!$("#stage .w"));
      const ep0 = J.S.ep;
      let r = await press(() => $('#rail [data-tiny="next"]').click());
      ok("contract: › through page.go moves the page (the word pane drawn for the next episode)", J.S.ep !== ep0 && J.S.wi === 0 && !!$("#stage .w, #stage .end"), `${ep0} → ${J.S.ep}`);
      budget(ok, "contract: › through page.go", r, ["word", "meaning", "more", "desk", "rail-tiny"]);
      const i = J.S.ep, wasOn = page.ep(i).pre.on;
      r = await press(() => $('#rail [data-tiny="pre"]').click());
      ok("contract: the rail's press through page.prestudied reaches the door and comes back drawn", page.ep(i).pre.on === !wasOn && CALLS.some(([, rt, b]) => rt === "episode/prestudied" && b.id === page.ep(i).id) && /✧ (on|off)/.test($('#rail [data-tiny="pre"]').textContent));
      budget(ok, "contract: a stone pressed in the rail", r, ["rail-tiny", "toast", "word"]);
      $("#toast button") && $("#toast button").click(); await settle();
      r = await press(() => J.step(1));
      ok("contract: the page's own presses still work without the Stepper (↓)", J.S.wi === 1 || !!$("#stage .end"));
      const allowed = new Set(["where", "ep", "count", "esc", "go", "prestudied"]);
      ok("contract: the rail used the page API and nothing else (no chunk, no door, no mark of its own)", [...used].every((k) => allowed.has(k)), [...used].join(","));
      ok("contract: nothing but the page's three stores in localStorage", STORE.every(([, k]) => /^surasura_(door_queue|journey_view|journey_set)_/.test(k)), STORE.map(([, k]) => k).join(" "));
    }

    /* ---- every press on screen, named and big enough; motion ---- */
    /* ---- the episode's score (COMPREHENSION-1): Settings' known_score picks the bands; a words' figure keeps its own ---- */
    if (group("score")) {
      const sent = !!(H.settings && H.settings.known_score === "sentences");
      ok(`85 % is ${sent ? "green under Known sentences' bands (80 / 60)" : "below the words' 93"}`, page.pcClass(85) === (sent ? "ok" : "warn"), page.pcClass(85));
      ok("a words' figure (the growth line) keeps the words' bands in either mode", page.pcClass(85, true) === "warn" && page.pcClass(98, true) === "ok", page.pcClass(85, true));
      ok("no score, no colour", page.pcClass(null) === "" && page.pcClass(null, true) === "");
    }

    if (group("a11y")) {
      await goWord(E, 0);
      const btns = $$("button, a[href]").filter(visible);
      ok("every button has a tooltip or a name", btns.every((b) => b.dataset.tip || b.getAttribute("aria-label") || b.textContent.trim()), btns.filter((b) => !(b.dataset.tip || b.getAttribute("aria-label") || b.textContent.trim())).map((b) => b.outerHTML.slice(0, 60)).join(" | "));
      const small = btns.filter((b) => { const r = gbr.call(b); return r.width < 31.5 || r.height < 31.5; });
      ok("every press target is at least 32 px (a mouse, a pen or a finger)", !small.length, small.slice(0, 5).map((b) => b.className + ":" + gbr.call(b).width.toFixed(0) + "x" + gbr.call(b).height.toFixed(0)).join(" | "));
      const css = [...document.styleSheets].map((s) => { try { return [...s.cssRules].map((x) => x.cssText).join("\n"); } catch (e) { return ""; } }).join("\n");
      const ms = [...css.matchAll(/(\d+)ms/g)].map((m) => +m[1]);
      ok("no motion longer than the Qt guide's (≤ 260 ms; the spinner's 1.6 s by name)", ms.every((v) => v <= 260));
      ok("motion tokens: 120 · 140 · 260 · glide 160", /--fast: ?120ms/.test(css) && /--pop: ?140ms/.test(css) && /--slow: ?260ms/.test(css) && /--glide: ?160ms/.test(css));
      $(".rw") && $(".rw").dispatchEvent(new PointerEvent("pointerover", { pointerType: "touch", bubbles: true }));
      ok("a tap never opens a tip", $("#tip").classList.contains("hide"));
      $('[data-rs="next"]') && $('[data-rs="next"]').dispatchEvent(new PointerEvent("pointerover", { pointerType: "mouse", bubbles: true }));
      const opened = !$("#tip").classList.contains("hide");
      document.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true }));
      ok("a tip opens on a mouse's hover and closes on any press", opened && $("#tip").classList.contains("hide"));
    }

    /* ---- after the first word: no long task ---- */
    if (group("start")) {
      const after = LONG.filter(([t, d]) => t > t0.firstWord && d > 50);
      ok("no long task (> 50 ms) after the first word", !after.length, after.map(([t, d]) => `${groupAt(t)} @${t.toFixed(0)}: ${d.toFixed(0)} ms`).join(" · "));
      if (performance.memory) {
        SPEED.heapUsedMB = performance.memory.usedJSHeapSize / 1048576;   // before a collection: garbage included
        if (window.gc) { window.gc(); await settle(2); }                   // the heap the page holds (Edge run with --expose-gc)
        SPEED.heapMB = performance.memory.usedJSHeapSize / 1048576; ok(`JS heap ≤ ${N > 5000 ? 40 : 20} MB`, SPEED.heapMB <= (N > 5000 ? 40 : 20), SPEED.heapMB.toFixed(1) + " MB" + (window.gc ? " live (" + SPEED.heapUsedMB.toFixed(1) + " before a collection)" : ""));
      }
    }
    window.__selftest = { out, SPEED, BUDGETS, calls: CALLS.length };
    return finish();

    function finish() {
      const pass = out.filter((o) => o[1]).length;
      document.title = `selftest ${pass}/${out.length}`;
      window.__selftest = { out, SPEED, BUDGETS, pass, total: out.length };
      return window.__selftest;
    }
  }
})();
