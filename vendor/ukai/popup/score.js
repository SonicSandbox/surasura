// The score before Send (CONTRACT.md v10): for a video NOT in Surasura (its episode line says so), how hard it is for
// this learner — New arrivals' own estimate of its text, asked by itself when the popup opens (`📊 ~23 new · 91% known`,
// the words behind its ?). The text is the track Ukai holds (Netflix / Disney+: the chosen one, scored again when another
// is picked) or, on YouTube, the captions src/yt_captions.js's ladder finds (the page's, the player's, or Surasura's own
// fetch). Nothing is added to the library. And ▶ Study this now: Surasura's journey page on this one title.
// Words PROVISIONAL (src/stats.js scoreParts).

// The line in `box` from scoreParts' parts; `press` the 📊 press's action
function drawScoreLine(box, P, press) {
  const p = document.createElement('p');
  p.className = 'line' + (P.cls ? ' ' + P.cls : '');
  const words = document.createElement('span'); // (one item of the line's flex row: its spaces kept)
  let list = null;
  if (P.press) {
    const b = document.createElement('button');
    b.className = 'score-press';
    b.textContent = P.lead;
    b.onclick = press;
    words.append(b);
  } else {
    // its *~23 new ›* the press that grows the popup with the words (popup/words.js, UKAI-POPUP)
    const fold = P.lists && P.lists.length && P.newBit && P.lead.includes(P.newBit) ? self.UkaiWords.make(P.lists, P.newBit, P.lang) : null;
    if (fold) {
      const [before, after] = P.lead.split(P.newBit);
      words.append(before, fold.button, after);
    } else words.append(P.lead);
    if (P.pct) words.append(Object.assign(document.createElement('b'), { className: 'band-' + P.band, textContent: P.pct }), P.tail);
    if (fold) list = fold.list;
  }
  p.append(words);
  if (P.hint) p.append(self.UkaiHint.mark(P.hint));
  box.replaceChildren(p, ...(list ? [list] : []));
  box.hidden = false;
}

// how long a `pending` answer is followed while the popup is open (W14: never "no figure in a minute")
const LONG_MS = 10 * 60 * 1000;

// o = {box, tab, site, id, language (the episode line's: the open library's), title() -> the tab's title,
//      text(language, press) -> {cues, asr, partial, source, rung, log} (cues to score) | {download: true, rung, log}
//        (YouTube: Surasura's downloader fetches it) | {status: 'notrack' | 'nocc' | 'live' | 'captions' | ..., log},
//      study(on) -> ▶ beside Send shown or not, open() -> the popup is still open}
// -> {run(press), redraw(), stop(), again() (after the risk tick: asked again when it was what stood in the way), key}
function makeScore(o) {
  const D = self.SurasuraDelivery, S = self.UkaiStats;
  let last = null, ask = 0, later = null;
  const log = (data) => {
    try { chrome.runtime.sendMessage({ type: 'runLog', src: 'popup', ev: 'score', data: Object.assign({ site: o.site }, data) }).catch(() => {}); } catch (e) { /* reloaded */ }
  };
  function draw(r) {
    last = r;
    const P = S.scoreParts(r, { language: o.language, site: o.site });
    drawScoreLine(o.box, P, () => run(true));
    o.study(P.study);
  }
  // a final answer that can change by itself is asked again while the popup is open (W14); a newer ask or stop() ends it
  function settle(r, mine) {
    draw(r);
    if (S.again(r)) later = setTimeout(function scoreAgain() { if (mine === ask && o.open()) run(false); }, S.AGAIN_MS);
  }
  async function run(press) {
    clearTimeout(later);
    const mine = ++ask;
    const live = () => mine === ask && o.open();
    try {
      const token = (await chrome.storage.local.get('token').catch(() => ({}))).token || null;
      if (!token) return draw({ status: 'badtoken' }); // not connected: the Connect box above is the one step
      draw({ status: 'scoring' });
      const hi = await D.hello(fetch);
      if (mine !== ask) return;
      if (!hi) return settle({ status: 'offline' }, mine);
      // a Surasura before v10, or none of its libraries in this language: today's line (and the player is never asked)
      if (!(hi.contract >= 10) || !Array.isArray(hi.languages) || !hi.languages.includes(o.language)) return draw({ status: 'unsupported' });
      const got = (await o.text(o.language, !!press)) || { status: 'unsupported' };
      if (mine !== ask) return;
      const ladder = got.log && got.log.length ? got.log.join('; ') : undefined;
      if (got.status) { log({ rung: null, status: got.status, ladder }); return settle(got, mine); }
      const title = String(o.title() || '').slice(0, 300);
      const body = got.cues
        ? Object.assign({ schema: 1, language: o.language }, title ? { title } : {},
          { source: got.source, cues: got.cues, partial: !!got.partial, asr: !!got.asr })
        : Object.assign({ schema: 1, language: o.language }, title ? { title } : {}, press ? { press: true } : {});
      const r = await D.untilDone(() => D.postScore(token, o.site, o.id, body, fetch), () => D.getScore(token, o.site, o.id, fetch),
        { open: live, step: (p) => { if (mine === ask) draw(p); }, max: LONG_MS });
      if (mine !== ask || r.status === 'closed') return;
      log({ rung: got.rung || null, source: got.cues ? got.source : 'download', lines: got.cues ? got.cues.length : undefined,
        status: r.status, kind: r.kind || r.none || undefined, ladder });
      if (r.status === 'badtoken' && self.ukaiPair) self.ukaiPair.need();
      settle(r, mine);
    } catch (e) {
      if (mine === ask) { log({ status: 'error', why: String((e && e.message) || e) }); draw({ status: 'unsupported' }); }
    }
  }
  return {
    run,
    redraw: () => { if (last) draw(last); else run(false); },
    stop: () => { ask++; clearTimeout(later); },
    again: () => { if (last && last.status === 'refused' && last.kind === 'risk') run(false); },
  };
}

// YouTube's text for the score: the ladder (src/yt_captions.js) over this tab's page, from the popup only.
// -> what makeScore's text() gives
async function youtubeText(tab, video, lang, press, open) {
  if (press) return { download: true, rung: 3, log: ['pressed'] }; // (offered only once rungs 1-2 gave nothing)
  const send = async (m) => { try { return await chrome.tabs.sendMessage(tab.id, m); } catch (e) { return null; } };
  const r = await self.UkaiYtCaptions.ladder({
    page: async () => ((await send({ type: 'ytPage' })) || {}).page || null,
    heard: async (l) => ((await send({ type: 'ytHeard', lang: l })) || {}).heard || null,
    ask: (l) => send({ type: 'ytAsk', lang: l }),
    open,
    get: async (k) => (await chrome.storage.local.get(k))[k],
    set: (k, v) => chrome.storage.local.set({ [k]: v }),
    now: () => Date.now(),
  }, video, lang);
  if (r.rung === 1 || r.rung === 2) return { cues: r.cues, asr: r.asr, partial: false, source: r.source, rung: r.rung, log: r.log };
  if (r.rung === 3) return { download: true, rung: 3, log: r.log };
  const local = { 'no-captions': 'nocc', live: 'live', captions: 'captions' }[r.none];
  return { status: local || (r.none === 'closed' ? 'closed' : 'unsupported'), log: r.log };
}

// ▶ Study this now (CONTRACT.md v10, POST /v1/study/<site>/<id>): the video pauses in its tab, the button reads
// `⏳ Opening…`, Surasura opens its journey page on this one title in the browser. o = {tab, site, id, title, language(), say, open}
// -> the button (its `gone` true once an older Surasura said it has no such route: hidden for good)
function makeStudy(o) {
  const D = self.SurasuraDelivery;
  const b = document.createElement('button');
  b.className = 'study';
  b.textContent = '▶ Study this now';
  b.dataset.hint = 'Its new words, each with the line from this video its card would use, as if it were first in line. Nothing is added.';
  b.onclick = async () => {
    b.disabled = true;
    b.textContent = '⏳ Opening…';
    const pause = o.site === 'youtube' ? { type: 'ytPause' } : { type: 'player', op: 'pause' };
    try { await chrome.tabs.sendMessage(o.tab.id, pause); } catch (e) { /* the page can't be reached: the page opens all the same */ }
    let r;
    try {
      const token = (await chrome.storage.local.get('token').catch(() => ({}))).token || null;
      const go = () => D.postStudy(token, o.site, o.id, fetch);
      r = token ? await D.untilDone(go, go, { open: o.open, max: LONG_MS }) : { status: 'badtoken' };
    } catch (e) { r = { status: 'error', why: String((e && e.message) || e) }; }
    b.disabled = false;
    b.textContent = '▶ Study this now';
    if (r.status === 'closed') return;
    if (r.status === 'unsupported') { b.gone = true; b.hidden = true; return; }
    if (r.status === 'badtoken' && self.ukaiPair) self.ukaiPair.need();
    if (r.status === 'ok' && r.answer && r.answer.opened) { // (UKAI-WATCH-FIRST: its finish counts from this press)
      try { await chrome.runtime.sendMessage({ type: 'ytStudied', site: o.site, video: o.id, title: o.title || '',
        language: typeof o.language === 'function' ? o.language() : null }); } catch (e) { /* Ukai reloaded */ }
    }
    o.say(...({
      ok: ['▶ Its words open in your browser; close that tab to come back.', 'ok'],
      refused: ['✗ ' + (r.why || 'Surasura said no'), 'bad'],
      offline: ['⏳ Surasura isn\'t running', 'bad'],
      busy: ['⏳ Surasura is busy: try again in a moment', 'bad'],
      late: ['⏳ Surasura is still counting it', 'bad'],
      badtoken: ['🔗 Not connected: press Connect', 'bad'],
    }[r.status] || ['✗ Surasura didn\'t open it', 'bad', r.why]));
  };
  return b;
}
