importScripts('debug.js', 'delivery.js', 'hosts.js', 'auto.js', 'stats.js', 'yt_auto.js', 'watch_log.js', 'yt_captions.js', 'yt_finish.js', 'build.js');
const D = self.SurasuraDelivery;
const H = self.SurasuraHosts;
const A = self.SurasuraAuto;
const S = self.UkaiStats;
const Y = self.UkaiYtAuto;
const WL = self.UkaiWatchLog;
const F = self.UkaiYtFinish;
const B = self.UkaiBuild;
const deps = {
  fetch: (...a) => fetch(...a),
  storage: {
    get: (k) => chrome.storage.local.get(k).then((o) => o[k]),
    set: (k, v) => chrome.storage.local.set({ [k]: v }),
  },
};

// One flush at a time (the popup asks for the status every 2 s; the minute's alarm and startup flush too): two at once
// could each write back their own copy of the queue. A post Surasura never answers frees the next flush after a minute.
let flushing = null;
function flushOnce() {
  if (!flushing) flushing = D.bounded(D.flush(deps), 60000, 'the queue\'s post did not end').finally(() => { flushing = null; });
  return flushing;
}

// The run log (⚙ → Copy run log): what each run did, for the learner to hand back. Each line's start, stop and reason
// (from the recorder, src/walk.js), the capture's state, and every address change of the tab a run uses with what Ukai
// made of it. Kept in chrome.storage.local, the last LOG_MAX entries (a long episode's run, ~3 a line, and its start);
// gathered for LOG_WAIT and written together, one write at a time (one writer: this worker). Addresses only as site +
// path, and none off Netflix / Disney+.
const LOG_MAX = 3000, LOG_WAIT = 400;
let logChain = Promise.resolve(), logBuf = [], logTimer = null;
function runLog(src, ev, data, t) {
  logBuf.push(Object.assign({ t: typeof t === 'number' ? t : Date.now(), src, ev }, data || {}));
  if (!logTimer) logTimer = setTimeout(logFlush, LOG_WAIT);
  return logChain;
}
function logFlush() {
  clearTimeout(logTimer);
  logTimer = null;
  const add = logBuf;
  logBuf = [];
  if (!add.length) return logChain;
  logChain = logChain.then(async () => {
    const { runLog: l } = await chrome.storage.local.get('runLog');
    await chrome.storage.local.set({ runLog: (Array.isArray(l) ? l : []).concat(add).slice(-LOG_MAX) });
  }).catch(() => {});
  return logChain;
}
// an address for the log: on the player sites its host and path, elsewhere only that it is elsewhere
function where(url) {
  if (!url) return '(no address: a site Ukai can\'t see)';
  if (!onPlayerSite(url)) return '(off Netflix / Disney+)';
  try { const u = new URL(url); return u.hostname + u.pathname; } catch (e) { return '?'; }
}

async function status() {
  const q = (await deps.storage.get('queue')) || [];
  return { queued: q.length, hasToken: !!(await deps.storage.get('token')) };
}

async function ensureOffscreen() {
  const has = (await chrome.runtime.getContexts({ contextTypes: ['OFFSCREEN_DOCUMENT'] })).length > 0;
  if (!has) {
    await chrome.offscreen.createDocument({
      url: 'offscreen/offscreen.html',
      reasons: ['USER_MEDIA'],
      justification: 'Record short clips of the tab (picture and sound) for the lines Surasura asks for.',
    });
  }
}

function loadComplete(tabId, timeoutMs) {
  return new Promise((resolve) => {
    const timer = setTimeout(done, timeoutMs);
    function done() { clearTimeout(timer); chrome.tabs.onUpdated.removeListener(on); resolve(); }
    function on(id, info) { if (id === tabId && info.status === 'complete') done(); }
    chrome.tabs.onUpdated.addListener(on);
  });
}

// Minimizing Ukai's window can make Netflix's page 'hidden' so it neither seeks nor plays: off by default, the window
// is shrunk to a small one instead. Set to true to try minimizing again.
const MINIMIZE = false;

// Record by itself's own window on a site address: muted, not focused (it never takes the keys from what the learner
// is doing), a mark on its icon (the one press for a recording).
async function openOwnWindow(url) {
  if (!H.isSiteUrl(url, H.siteHosts(chrome.runtime.getManifest()))) return { error: 'not an allowed site address' };
  const win = await chrome.windows.create({ url, type: 'normal', width: 1100, height: 700, focused: false });
  const tab = win.tabs[0];
  await chrome.tabs.update(tab.id, { muted: true }); // nothing is heard before the capture takes over
  const { own } = await chrome.storage.session.get('own');
  await chrome.storage.session.set({ own: Object.assign({}, own, { [tab.id]: win.id }) });
  chrome.action.setBadgeBackgroundColor({ tabId: tab.id, color: '#f5b73b' }).catch(() => {});
  chrome.action.setBadgeText({ tabId: tab.id, text: '▶' }).catch(() => {}); // the icon to press, in this window
  quietUntilReady(tab.id); // not awaited
  return { ok: true, tabId: tab.id, windowId: win.id };
}

// The tabs whose capture is live (captureLive): from then on the walk alone plays and pauses there.
const capturing = new Set();

// Best effort: pause the video of a just-opened page as soon as its player answers (Netflix autoplays): Ukai's own
// window, and his tab given back on an episode's page. Never once a recording started: a pause landing after the walk's
// play left a line with "play did not start".
async function quietUntilReady(tabId) {
  for (let i = 0; i < 40; i++) {
    await new Promise((r) => setTimeout(r, 1000));
    if (capturing.has(tabId)) return;
    try {
      const s = await chrome.tabs.sendMessage(tabId, { type: 'player', op: 'state' });
      if (capturing.has(tabId)) return;
      if (s && s.result && s.result.ok && s.result.apiReady) {
        await chrome.tabs.sendMessage(tabId, { type: 'player', op: 'pause' });
        return;
      }
    } catch (e) { /* the page is still loading */ }
  }
}

// Pairing: the ask and the once-a-second wait live here, so the popup closing (it does when the learner clicks
// Surasura's window to press Allow) stops nothing. The popup reads `pending` ({pair, until}) and `pairResult`
// from session storage and redraws on chrome.storage.onChanged. The 'pair' alarm wakes the wait again if the service
// worker was stopped meanwhile (Chrome stops an idle one after 30 s).
const PAIR_MS = 10 * 60 * 1000; // Surasura keeps the question 10 min
// W11: Connect pressed with Surasura not running keeps asking by itself (`pending` with no `pair` yet), as long, every
// START_EVERY_MS: Surasura starting is the one step, no second press
const START_EVERY_MS = 2000;
let pairing = false;

async function pairStart() {
  const r = await D.pairAsk(chrome.runtime.getManifest().version, deps.fetch);
  if (r.status !== 'asked' && r.status !== 'offline') return r;
  await chrome.storage.session.remove('pairResult');
  await chrome.storage.session.set({ pending: { pair: r.status === 'asked' ? r.pair : null, until: Date.now() + PAIR_MS } });
  chrome.alarms.create('pair', { periodInMinutes: 0.5 });
  pairWait(); // not awaited
  return r.status === 'asked' ? r : { status: 'starting' };
}

async function pairEnd(result) {
  await chrome.storage.session.remove('pending');
  if (result) await chrome.storage.session.set({ pairResult: result });
  await chrome.alarms.clear('pair');
}

async function pairWait() {
  if (pairing) return;
  pairing = true;
  try {
    for (;;) {
      const { pending } = await chrome.storage.session.get('pending');
      if (!pending) return void (await chrome.alarms.clear('pair')); // cancelled in the popup
      if (Date.now() > pending.until) return void (await pairEnd({ status: pending.pair ? 'gone' : 'offline' }));
      if (!pending.pair) { // Surasura not running yet: asked again until it answers (Cancel in the popup stops it)
        const a = await D.pairAsk(chrome.runtime.getManifest().version, deps.fetch);
        if (a.status === 'asked') {
          const now = (await chrome.storage.session.get('pending')).pending;
          if (now) await chrome.storage.session.set({ pending: { pair: a.pair, until: Date.now() + PAIR_MS } });
        } else if (a.status !== 'offline' && a.status !== 'busy') return void (await pairEnd(a)); // closed, unsupported, rejected
        await new Promise((res) => setTimeout(res, START_EVERY_MS));
        continue;
      }
      const r = await D.pairClaim(pending.pair, deps.fetch);
      if (r.status === 'allowed') {
        await chrome.storage.local.set({ token: r.token }); // first: it is handed over once
        await chrome.storage.local.remove('lostToken');
        await pairEnd(null);
        flushOnce().catch(() => {}); // sends what was waiting
        return;
      }
      if (r.status !== 'waiting' && r.status !== 'busy') return void (await pairEnd(r)); // denied, gone, offline, rejected
      await new Promise((res) => setTimeout(res, 1000));
    }
  } finally {
    pairing = false;
  }
}

// Record by itself (the option; src/auto.js): the window Ukai opens when episodes wait. `auto` (session storage) is
// that window; the option and the back-off live in local storage.
const SITE_TABS = ['*://*.netflix.com/*', '*://*.disneyplus.com/*'];
const ownTabIds = async () => Object.keys((await chrome.storage.session.get('own')).own || {}).map(Number);
const offStatus = () => chrome.runtime.sendMessage({ to: 'offscreen', type: 'status' }).catch(() => null);
const autoEnv = {
  now: () => Date.now(),
  get: async (k) => (await chrome.storage[k === 'auto' ? 'session' : 'local'].get(k))[k],
  set: (k, v) => chrome.storage[k === 'auto' ? 'session' : 'local'].set({ [k]: v }),
  remove: (k) => chrome.storage[k === 'auto' ? 'session' : 'local'].remove(k),
  token: async () => (await chrome.storage.local.get('token')).token || null,
  jobs: (token) => D.getJobs(token, deps.fetch),
  players: async () => H.watchTabs(await chrome.tabs.query({ url: SITE_TABS }), await ownTabIds()),
  running: async () => { const st = await offStatus(); return !!st && st.state === 'running'; },
  busy: async () => {
    if (takingOver) return true; // Record now / the season walk is opening its window
    const st = await offStatus();
    if (st && st.state === 'running') return true;
    for (const id of await ownTabIds()) { try { await chrome.tabs.get(id); return true; } catch (e) { /* closed */ } }
    return false;
  },
  open: (url) => openOwnWindow(url),
  notice: (tabId) => { showNotice(tabId); }, // not awaited: the page is still loading
  close: (tabId, windowId) => closeOwnTab(tabId, windowId),
  stop: () => chrome.runtime.sendMessage({ to: 'offscreen', type: 'stop', why: 'stopped (a video started in another tab)' }).catch(() => {}),
  exists: async (windowId) => { try { await chrome.windows.get(windowId); return true; } catch (e) { return false; } },
  result: async () => { const st = await offStatus(); return st && st.state === 'finished' ? st.result : null; },
  locked: (fn) => autoSerial(fn),
};

// Ukai's tab goes; the window too unless he put a tab of his own in it
async function closeOwnTab(tabId, windowId) {
  const others = (await chrome.tabs.query({ windowId }).catch(() => [])).filter((t) => t.id !== tabId);
  if (others.length) await chrome.tabs.remove(tabId).catch(() => {});
  else await chrome.windows.remove(windowId).catch(() => {});
}

// The look, a window closing and the press change `auto` one at a time (each reads it, waits, then writes it).
// Nothing under the lock waits on Surasura, and each turn gives up after LOCK_MS: a Chrome call that never answers
// would otherwise hold Record now, the start of a run and every later look for good. A turn given up on may still
// finish later and write `auto` beside the next one: only when a Chrome call hangs for 20 s, never in normal use.
const LOCK_MS = 20000;
let autoChain = Promise.resolve();
function autoSerial(fn) {
  const p = autoChain.then(() => D.bounded(fn(), LOCK_MS, 'Ukai\'s own state was busy too long'));
  autoChain = p.catch(() => {});
  return p;
}

// a look asked for while one runs (his tab became a player meanwhile) runs again right after it, never dropped
let autoLooking = false, autoAgain = false;
async function autoTick() {
  if (autoLooking) { autoAgain = true; return; }
  autoLooking = true;
  try {
    do {
      autoAgain = false;
      try {
        const r = await A.tick(autoEnv); // takes the lock itself, around what changes `auto`
        if (r !== 'off') globalThis.UKAI_DEBUG && console.log('[surasura] record by itself:', r);
      } catch (e) {
        globalThis.UKAI_DEBUG && console.log('[surasura] record by itself failed:', e);
      }
    } while (autoAgain);
  } finally {
    autoLooking = false;
  }
}

// Record now or the season walk takes over from Record by itself's window still waiting for the press (never two
// players on one account). `takingOver` until its run has started: a look meanwhile reads busy. A give-way the lock
// could not run is skipped: Record now still starts.
let takingOver = 0;
async function autoGiveWay(start) {
  takingOver++;
  try {
    const w = await autoSerial(() => A.giveWay(autoEnv)).catch(() => null);
    if (w) await closeOwnTab(w.tabId, w.windowId);
    return await start();
  } finally {
    takingOver--;
  }
}

// Record by itself's window waiting for its one click
async function waitsForClick(tabId) {
  const w = await autoEnv.get('auto');
  return !!w && w.tabId === tabId && !w.started;
}

// Record now and the season walk run in the tab he pressed in: `lent` (session storage) is that tab while the run lasts,
// {tabId, home, muted, ids, left?}: the address to bring him back to, its mute as he had it, the episodes the
// run may show. Only on his press: the popup's getMediaStreamId for that tab is Chrome's leave to record it.
async function startHere(m) {
  // one start at a time (two popups pressed at once): taken before anything is awaited
  if (lending) return { ok: false, why: 'Ukai is already starting. Wait a moment.' };
  lending = true;
  try {
    let tab;
    try { tab = await chrome.tabs.get(m.tabId); } catch (e) { return { ok: false, why: 'That tab is gone.' }; }
    // his tab is navigated through the episodes: only one already on Netflix or Disney+ (never his mail, say)
    if (!onPlayerSite(tab.url)) return { ok: false, why: 'Open Ukai on a Netflix or Disney+ tab.' };
    const st = await offStatus(); // never over a run already on
    if (st && st.state === 'running') return { ok: false, why: 'Ukai is already recording. Stop that first.' };
    return await lend(tab, m);
  } finally {
    lending = false;
  }
}
// Netflix or Disney+ (not YouTube, though Ukai may read its addresses): where a run's tab may be
const onPlayerSite = (url) => !!url && H.isSiteUrl(url, ['netflix.com', 'disneyplus.com']);
let lending = false;
async function lend(tab, m) {
  const season = m.kind === 'season';
  const ids = (season ? (m.episodes || []).map((e) => e.id) : (m.jobs || []).map((j) => j.video_id)).map(String).filter(Boolean);
  return autoGiveWay(async () => {
    await chrome.storage.session.set({ lent: { tabId: tab.id, home: tab.url, muted: !!(tab.mutedInfo && tab.mutedInfo.muted), ids } });
    runLog('bg', 'lent', { tab: tab.id, kind: season ? 'season' : 'record', home: where(tab.url), ids, version: chrome.runtime.getManifest().version });
    await ensureOffscreen();
    const fwd = season ? { episodes: m.episodes, language: m.language } : { jobs: m.jobs, here: true };
    const r = await chrome.runtime.sendMessage(Object.assign({ to: 'offscreen', type: season ? 'startSeason' : 'start', tabId: tab.id, streamId: m.streamId, token: m.token }, fwd)).catch((e) => ({ ok: false, why: String((e && e.message) || e) }));
    if (!r || !r.ok) {
      await chrome.storage.session.remove('lent');
      return { ok: false, why: (r && r.why) || 'no answer' };
    }
    return { ok: true };
  });
}

const getLent = async () => (await chrome.storage.session.get('lent')).lent || null;

// an address the run itself shows: one of its episodes (the site may add to the address, never drop the id)
function onRunPage(url, ids) {
  let u;
  try { u = new URL(String(url)); } catch (e) { return false; }
  return onPlayerSite(url) && (ids || []).some((id) => u.pathname.includes(id));
}

// He went elsewhere in that tab, or closed it: the run stops at once and never pulls him back (`left`).
async function leaveLent(tabId, why) {
  const lent = await getLent();
  if (!lent || lent.tabId !== tabId || lent.left) return;
  await chrome.storage.session.set({ lent: Object.assign({}, lent, { left: true }) });
  runLog('bg', 'left', { tab: tabId, why });
  await chrome.runtime.sendMessage({ to: 'offscreen', type: 'stop', why }).catch(() => {});
}

// He left the tab (`lentMoved`, on each address change Chrome reports): took it off Netflix / Disney+ (or out of Ukai's
// sight: Ukai has no `tabs` permission, so on a site it has no host permission for Chrome gives no address at all), or
// to another page of the site right after his own click or key in that tab (`lastInput`: its logo, an episode he picked,
// search). Not his:
// - the walk's own openings (`opening`, until its `settled`) and the site's redirects meanwhile, on the site;
// - a load with no new address on the sites (a reload, a frame);
// - the run's own episodes (the site adds to the address, never drops the id);
// - another page of the site's own, no hand of his in it: Netflix plays the next episode at an episode's end in the same
//   page, only its address changing (UKAI-AUTO-4: this stopped a live run as "you left the tab"). The walk sees it and
//   takes the tab back to its episode (src/walk.js backOnJob).
// A new page loaded in the tab that the walk did not open (`docStart`, from the content script: also a page the back
// button brings back whole) is his too, unless it is one of the run's episodes loaded again.
const opening = new Set();
function moveVerdict(u, hasUrl, isOpening, ids) {
  if (!onPlayerSite(u)) return 'his';
  if (!hasUrl || isOpening) return isOpening ? 'opening' : 'reload';
  if (onRunPage(u, ids)) return 'run';
  return 'page'; // another page of the site: his only right after his click or key there
}
// his hand in the tab: the ms since his last click or key there (the content script counts only the browser's own,
// trusted events), or null. A move this soon after one is his.
const INPUT_MS = 15000;
async function lastInput(tabId) {
  const r = await D.bounded(chrome.tabs.sendMessage(tabId, { type: 'lastInput' }), 2000, 'no answer').catch(() => null);
  return r && typeof r.ago === 'number' ? r.ago : null;
}
// (`wasOpening` read when Chrome told it, before anything is awaited: the walk's `settled` may land meanwhile)
async function lentMoved(tabId, url, wasOpening = opening.has(tabId)) {
  const lent = await getLent();
  if (!lent || lent.tabId !== tabId || lent.left) return;
  const u = url || ((await chrome.tabs.get(tabId).catch(() => null)) || {}).url;
  let verdict = moveVerdict(u, !!url, wasOpening, lent.ids), input;
  if (verdict === 'page') {
    input = await lastInput(tabId);
    verdict = input !== null && input < INPUT_MS ? 'his' : 'site-moved-on';
  }
  runLog('bg', 'address', { tab: tabId, to: where(u), verdict, input: input === undefined ? undefined : input === null ? 'none' : input + ' ms ago' });
  if (verdict === 'his') await leaveLent(tabId, 'stopped (you left the tab)');
}
async function docStarted(tabId, url, restored, wasOpening = opening.has(tabId)) {
  const lent = await getLent();
  if (!lent || lent.tabId !== tabId || lent.left) return;
  const ours = wasOpening || onRunPage(url, lent.ids);
  runLog('bg', 'new-page', { tab: tabId, to: where(url), restored: restored || undefined, verdict: wasOpening ? 'opening' : ours ? 'run' : 'his' });
  if (!ours) await leaveLent(tabId, 'stopped (the tab loaded a page Ukai didn\'t open)');
}

// The run is over: Record by itself's window closes; his tab goes back to where he pressed (unless he went elsewhere
// himself), its episode page paused, and its sound as he had it.
async function runEnded(tabId) {
  capturing.delete(tabId);
  opening.delete(tabId);
  const { own } = await chrome.storage.session.get('own');
  if (own && Object.prototype.hasOwnProperty.call(own, tabId)) {
    await chrome.windows.remove(own[tabId]).catch(() => {});
    return;
  }
  const lent = await getLent();
  if (!lent || lent.tabId !== tabId) return;
  await chrome.storage.session.remove('lent');
  runLog('bg', 'run-ended', { tab: tabId, left: !!lent.left, home: where(lent.home) });
  let tab;
  try { tab = await chrome.tabs.get(tabId); } catch (e) { return; } // closed
  // no address (a site Ukai can't see: he went there) or he left: never pulled back
  if (!lent.left && onPlayerSite(tab.url) && tab.url !== lent.home && onPlayerSite(lent.home)) {
    await chrome.tabs.update(tabId, { url: lent.home }).catch(() => {});
    await loadComplete(tabId, 60000);
    if (H.isWatchUrl(lent.home)) await quietUntilReady(tabId); // an episode page plays by itself: paused before its sound comes back
  }
  await chrome.tabs.update(tabId, { muted: lent.muted }).catch(() => {});
}

// the words on the page of the waiting window, once its content script answers (best effort)
async function showNotice(tabId) {
  const text = A.noticeText();
  for (let i = 0; i < 40; i++) {
    await new Promise((r) => setTimeout(r, 1000));
    if (!(await waitsForClick(tabId))) return; // pressed or closed meanwhile
    try {
      const r = await chrome.tabs.sendMessage(tabId, { type: 'notice', text });
      if (r && r.ok) return;
    } catch (e) { /* the page is still loading */ }
  }
}

const OWN = new Set(['runLog', 'docStart', 'pair', 'forgetToken', 'muteTab', 'startHere', 'tabAlive', 'captureLive', 'runEnded', 'settled', 'openFailed', 'openOk', 'content', 'send', 'status', 'startBatch', 'page', 'navigate', 'closeTab', 'stats', 'ytOpened', 'watched', 'riskTicked']);

// Only a tab Ukai opened itself, or the one he lent with his press for the run on now, may be recorded, un-muted,
// muted, paged or navigated (never another of his tabs).
const NOT_OWN = { ok: false, why: 'Ukai records only in the tab you pressed Record now in, or in its own window.' };
async function isOwn(tabId) {
  const { own, lent } = await chrome.storage.session.get(['own', 'lent']);
  if (lent && lent.tabId === tabId && !lent.left) return true;
  return !!own && Object.prototype.hasOwnProperty.call(own, tabId);
}

// An episode that would not open, counted across runs (`openFails`, local storage, by job) -> the count now
async function openFailed(job) {
  const { openFails } = await chrome.storage.local.get('openFails');
  const all = Object.assign({}, openFails, { [job]: ((openFails || {})[job] || 0) + 1 });
  await chrome.storage.local.set({ openFails: all });
  return all[job];
}
async function openOk(job) {
  const { openFails } = await chrome.storage.local.get('openFails');
  if (!openFails || !(job in openFails)) return;
  const all = Object.assign({}, openFails);
  delete all[job];
  await chrome.storage.local.set({ openFails: all });
}

chrome.runtime.onMessage.addListener((m, sender, reply) => {
  if (!m || (m.to && m.to !== 'background') || !OWN.has(m.type)) return false; // not for us: let others answer
  (async () => {
    switch (m.type) {
      case 'runLog': runLog(String(m.src || 'rec'), String(m.ev || '?'), m.data && typeof m.data === 'object' ? m.data : {}, m.t); return { ok: true };
      case 'docStart': { // the content script: a new page in a tab (top frame only)
        const tabId = sender && sender.tab && sender.tab.id;
        if (typeof tabId === 'number' && !(sender.frameId > 0)) await docStarted(tabId, m.url || sender.url, !!m.restored);
        return { ok: true };
      }
      case 'pair': return pairStart();
      case 'forgetToken': await D.forgetToken(m.token); return { ok: true }; // a 401 in the offscreen document
      case 'send': {
        const r = await D.deliver(m.payload, deps);
        // in Surasura now (or already): the episode line and the icon ask its figures again
        if (r.status === 'added' || r.status === 'exists') await S.drop(chrome.storage.session, { site: m.payload.site, id: m.payload.video_id });
        globalThis.UKAI_DEBUG && console.log('[surasura] send ->', r.status, r.queued ? '(queued)' : '', r.why || '');
        return r;
      }
      case 'status': {
        // never waits on the queue's posts: a slow Surasura must not read as a background that is not answering
        flushOnce().catch(() => {});
        return Object.assign(await status(), { running: !!(await D.hello(deps.fetch)) });
      }
      case 'startBatch': {
        if (!(await isOwn(m.tabId))) return NOT_OWN;
        await ensureOffscreen();
        const r = await chrome.runtime.sendMessage(Object.assign({}, m, { to: 'offscreen', type: 'start' }));
        // the press in the window Ukai opened by itself: the run is on. Marked after the answer, never before it: the
        // popup must hear "started" at once, even while the lock is busy.
        if (r && r.ok) {
          autoSerial(() => A.pressed(autoEnv, m.tabId)).then((on) => {
            if (on) chrome.tabs.sendMessage(m.tabId, { type: 'notice', text: null }).catch(() => {});
          }).catch(() => {});
        }
        return r;
      }
      case 'content': { // offscreen -> content script in the tab
        if (!(await isOwn(m.tabId))) return NOT_OWN;
        try { return await chrome.tabs.sendMessage(m.tabId, m.msg); } catch (e) { return { error: String(e.message || e) }; }
      }
      case 'page': { // offscreen -> player in the tab
        if (!(await isOwn(m.tabId))) return NOT_OWN;
        try {
          return await chrome.tabs.sendMessage(m.tabId, { type: 'player', op: m.op, args: m.args });
        } catch (e) {
          return { error: String(e.message || e) };
        }
      }
      case 'navigate': {
        // only to this extension's own site hosts (the address may come from Surasura or a page)
        if (!H.isSiteUrl(m.url, H.siteHosts(chrome.runtime.getManifest()))) return { error: 'not an allowed site address' };
        if (!(await isOwn(m.tabId))) return NOT_OWN;
        const lent = await getLent();
        if (lent && lent.tabId === m.tabId) {
          // his tab off Ukai's sites (or out of Ukai's sight): he went elsewhere; it is never navigated back
          const t = await chrome.tabs.get(m.tabId).catch(() => null);
          if (!t || !onPlayerSite(t.url)) {
            await leaveLent(m.tabId, 'stopped (you left the tab)');
            return NOT_OWN;
          }
        }
        opening.add(m.tabId); // until the walk's `settled`: the site's redirects are not his
        runLog('bg', 'navigate', { tab: m.tabId, to: where(m.url) });
        await chrome.tabs.update(m.tabId, { url: m.url });
        await loadComplete(m.tabId, 60000);
        return { ok: true };
      }
      case 'settled': {
        if (!(await isOwn(m.tabId))) return NOT_OWN;
        opening.delete(m.tabId);
        runLog('bg', 'settled', { tab: m.tabId, ok: !!m.ok });
        // an episode that would not open, or his own move while it opened: his when the tab is off Ukai's sites now
        if (!m.ok) {
          const t = await chrome.tabs.get(m.tabId).catch(() => null);
          if (t && !onPlayerSite(t.url)) await leaveLent(m.tabId, 'stopped (you left the tab)');
        }
        return { ok: true };
      }
      case 'stats': { // the popup's episode line: the same figures (and the same ask) as the icon's
        let r = await statsFor(m.url, m.fresh);
        // a held video's captions on their way (UKAI-STALE): a moment's wait, then its line as it is now
        const v = r.status === 'ok' ? S.videoOf(m.url || '') : null;
        const held = v ? heldRuns.get(v.id) : null;
        if (held && (await D.bounded(held, HELD_WAIT_MS, 'late').catch(() => null)) === 'sent') r = await statsFor(m.url, true);
        await badgeTab(m.tabId, m.url);
        return r;
      }
      case 'startHere': { // the run moves this tab from episode to episode: no one episode's % on it meanwhile
        chrome.action.setBadgeText({ tabId: m.tabId, text: '' }).catch(() => {});
        return startHere(m);
      }
      case 'runEnded': await runEnded(m.tabId); return { ok: true };
      case 'openFailed': return { count: await openFailed(m.job) };
      case 'openOk': await openOk(m.job); return { ok: true };
      case 'tabAlive': { // also offscreen's question before it captures: a {to: 'offscreen'} start skips this file
        // a closed tab first: closing it marks it left before its Stop goes, and its words are "closed", never "left"
        try { await chrome.tabs.get(m.tabId); } catch (e) { return { alive: false }; }
        if (!(await isOwn(m.tabId))) return Object.assign({ alive: false }, NOT_OWN);
        return { alive: true };
      }
      case 'captureLive': {
        // the capture is live: the tab un-muted (its sound goes only into the capture now, never to the speakers).
        // Ukai's own window is made small too; his tab stays as it is.
        if (!(await isOwn(m.tabId))) return NOT_OWN;
        capturing.add(m.tabId);
        runLog('bg', 'capture-live', { tab: m.tabId });
        await chrome.tabs.update(m.tabId, { muted: false }).catch(() => {});
        const { own } = await chrome.storage.session.get('own');
        if (!own || !Object.prototype.hasOwnProperty.call(own, m.tabId)) return { ok: true };
        chrome.action.setBadgeText({ tabId: m.tabId, text: '' }).catch(() => {});
        chrome.tabs.sendMessage(m.tabId, { type: 'notice', text: null }).catch(() => {}); // never in a clip
        if (MINIMIZE) await chrome.windows.update(own[m.tabId], { state: 'minimized' }).catch(() => {});
        else await chrome.windows.update(own[m.tabId], { width: 480, height: 320 }).catch(() => {});
        return { ok: true };
      }
      case 'muteTab': { // the capture is ending: the tab's sound would come back to the speakers
        if (!(await isOwn(m.tabId))) return NOT_OWN;
        runLog('bg', 'mute', { tab: m.tabId, on: !!m.on });
        await chrome.tabs.update(m.tabId, { muted: !!m.on }).catch(() => {});
        return { ok: true };
      }
      case 'closeTab': {
        try { await chrome.tabs.remove(m.tabId); } catch (e) { /* already closed */ }
        return { ok: true };
      }
      // Add YouTube videos I open (src/yt_auto.js): the content script on a YouTube watch page (top frame only)
      case 'ytOpened': {
        if (!fromYoutube(sender)) return { ok: false };
        const r = await Y.opened(ytEnv, m.video, m.audio, sender.tab.id);
        // its line asks again (added; or 'in': its link already running, the "not in" figures asked before kept no longer)
        if (r === 'added' || r === 'in') await S.drop(chrome.storage.session, { site: 'youtube', id: m.video });
        if (r === 'followed') statsFor(Y.watchUrl(m.video)).catch(() => {}); // (one Surasura keeps through the wait: its captions)
        globalThis.UKAI_DEBUG && console.log('[surasura] youtube add:', m.video, r);
        return { ok: true, did: r };
      }
      // The YouTube risk OK just given in Ukai (its popup or ⚙ page): the videos Surasura refused for it today are asked
      // again at their next open (Add YouTube videos I open's day-long skip forgotten; one already in is then just 'in')
      case 'riskTicked': await ytEnv.locked(() => ytEnv.set('ytSkip', {})); return { ok: true };
      // A Japanese video's seconds (a content script, top frame only; src/watch_log.js): when its tab hides and once
      // when he leaves it (`done`). Into the watch-time log, and a YouTube video Ukai follows its seconds; never a run's
      // own tab (the walk plays lines for clips: not his watching).
      // The finish (src/yt_finish.js, CONTRACT.md v13): a YouTube page's measure of how far it played (top frame only)
      case 'ytReach': {
        if (!fromYoutube(sender)) return { ok: false };
        const r = await F.progress(finishEnv, 'youtube', m.video, sender.tab.id, m.start, m);
        if (r === 'finished') F.send(finishEnv).catch(() => {}); // (at once: autoplay may take the tab)
        return { ok: true, did: r };
      }
      // ▶ Study this now opened Surasura's page (the popup, on its `opened` answer): that video's record starts
      case 'ytStudied': {
        if (sender && sender.tab) return { ok: false }; // (the popup's alone, never a page's)
        return { ok: await F.studied(finishEnv, String(m.site || ''), m.video, m.title, m.language) };
      }
      case 'ytFinishState': return { state: await F.stateOf(finishEnv, m.video) };
      case 'watched': {
        const site = WATCH_SITES[m.site];
        if (!site || !sender || !sender.tab || typeof sender.tab.id !== 'number' || sender.frameId > 0 ||
          !H.isSiteUrl(sender.url || sender.tab.url, [site]) || (m.site !== 'youtube' && (await isOwn(sender.tab.id)))) return { ok: false };
        if (m.site === 'youtube') {
          await Y.played(ytEnv, m.video, m.seconds, m.ended === true, sender.tab.id);
          if (m.done) await Y.left(ytEnv, m.video);
        }
        await WL.played(logEnv, { site: m.site, video: m.video, language: m.language, start: m.start, seconds: m.seconds, done: m.done === true }, sender.tab.id);
        if (m.done) ytSweepSoon();
        return { ok: true };
      }
    }
  })().then(reply, (e) => reply({ status: 'error', error: String(e), why: String(e) }));
  return true; // async reply
});

// The episode line and the % on Ukai's icon (CONTRACT.md v4): Surasura's own figures for the video a tab plays
// (src/stats.js). Asked when a tab moves to a video, at the popup's open and after a Send; kept per video for
// S.TTL, so the minute's look asks again only once they are older. -> {status, stats?}: 'none' for a tab on no video.
// Surasura not answering: the icon asks no more for a minute (the popup, `fresh`, always asks).
// Kept in chrome.storage.session (the worker stops between the minute's looks): not answering or busy, a minute; a
// Surasura too old for the line, half an hour.
const QUIET = { offline: 60000, busy: 60000, unsupported: 30 * 60000 };
async function statsFor(url, fresh) {
  const v = url ? S.videoOf(url) : null;
  if (!v) return { status: 'none' };
  const { token } = await chrome.storage.local.get('token');
  if (!token) return { status: 'badtoken' }; // not connected: nothing is asked
  const now = Date.now();
  if (!fresh) {
    const s = await S.kept(chrome.storage.session, v, now);
    if (s) return { status: 'ok', stats: s };
  }
  const quiet = await chrome.storage.session.get('statsQuiet').catch(() => ({}));
  if (!fresh && quiet.statsQuiet && now < quiet.statsQuiet.until) return { status: quiet.statsQuiet.status };
  const r = await D.getStats(token, v.site, v.id, deps.fetch);
  if (r.status === 'ok') await S.keep(chrome.storage.session, v, r.stats, now);
  if (r.status === 'ok') heldLook(v, r.stats); // (UKAI-STALE: a video Surasura keeps through YouTube's wait)
  const until = QUIET[r.status];
  await (until ? chrome.storage.session.set({ statsQuiet: { until: now + until, status: r.status } })
    : chrome.storage.session.remove('statsQuiet')).catch(() => {});
  return r;
}

// A video Surasura keeps through YouTube's wait (its line's `pending` 'held', UKAI-STALE): the page's own captions
// sent for it (src/yt_auto.js heldCaptions), so it comes in now; the ask kept per video, so the popup's line can wait
// for it a moment (HELD_WAIT_MS) and show what came of it
const HELD_WAIT_MS = 5000;
const heldRuns = new Map();
const heldEnv = {
  now: () => Date.now(),
  get: async (k) => (await chrome.storage.session.get(k))[k],
  set: (k, v) => chrome.storage.session.set({ [k]: v }),
  token: async () => (await chrome.storage.local.get('token')).token || null,
  tabOf: async (video) => {
    for (const t of await chrome.tabs.query({ url: ['*://*.youtube.com/*'] }).catch(() => [])) {
      const v = S.videoOf(t.url || '');
      if (v && v.site === 'youtube' && v.id === video && !(await isOwn(t.id))) return t.id;
    }
    return null;
  },
  captions: async (tab, video, lang) => {
    const got = await globalThis.UkaiYtCaptions.forSend(ytTabEnv(tab), video, lang, { ask: true }).catch((e) => ({ none: 'error', log: [String(e)] }));
    runLog('bg', 'yt-captions', { video, held: true, got: got.captions ? (got.captions.asr ? 'asr' : 'manual') : got.none,
      lines: got.captions ? got.captions.cues.length : undefined, ladder: (got.log || []).join('; ') || undefined });
    return got.captions || null;
  },
  followed: async (video) => { const e = ((await chrome.storage.local.get('ytAuto')).ytAuto || {})[video]; return !!e && e.state === 'added'; },
  post: (token, url, auto, caps) => D.postYoutube(token, [url], deps.fetch, auto, caps),
};
function heldLook(v, stats) {
  if (!v || v.site !== 'youtube' || !stats || stats.pending !== 'held') return null;
  if (!heldRuns.has(v.id)) {
    const p = Y.heldCaptions(heldEnv, v.id, stats.language).then(async (did) => {
      if (did !== 'soon' && did !== 'asking') runLog('bg', 'yt-held', { video: v.id, did });
      if (did === 'sent' || did === 'in') await S.drop(chrome.storage.session, v); // (its line: asked afresh)
      return did;
    }).catch(() => 'failed').finally(() => heldRuns.delete(v.id));
    heldRuns.set(v.id, p);
  }
  return heldRuns.get(v.id);
}

// The tab's mark: its video's % in its band's colour, while the setting is on (`badge`, on unless turned off). None on
// a tab with no video, no figure, Surasura not answering; never on Ukai's own window (its ▶) or the tab a run uses.
async function badgeTab(tabId, url) {
  if (tabId == null || (await isOwn(tabId))) return;
  const on = S.badgeOn(await chrome.storage.local.get('badge'));
  const r = on ? await statsFor(url) : { status: 'off' };
  // not in Surasura: the score its popup asked, as Surasura keeps it (W3a; GET only reads what was kept: nothing counted)
  const v = r.status === 'ok' && !r.stats.in_library && !r.stats.removed ? S.videoOf(url || '') : null;
  const token = v ? (await chrome.storage.local.get('token')).token : null;
  const sc = token ? await D.getScore(token, v.site, v.id, deps.fetch).catch(() => null) : null;
  // the tab moved on meanwhile (its own move sets its mark), or became Ukai's own / a run's: left as it is
  const t = await chrome.tabs.get(tabId).catch(() => null);
  if (!t || (await isOwn(tabId))) return;
  const was = S.videoOf(url || ''), now = S.videoOf(t.url || '');
  if ((was && S.keyOf(was)) !== (now && S.keyOf(now))) return;
  const b = S.badge(r.stats, sc && sc.status === 'ok' ? sc.answer : null);
  if (b.text) {
    await chrome.action.setBadgeBackgroundColor({ tabId, color: b.color }).catch(() => {});
    if (chrome.action.setBadgeTextColor) await chrome.action.setBadgeTextColor({ tabId, color: b.ink }).catch(() => {});
  }
  await chrome.action.setBadgeText({ tabId, text: b.text }).catch(() => {});
}

// every tab on a video (the minute's look; the setting turned on or off)
async function badgeAll() {
  const tabs = await chrome.tabs.query({ url: ['*://*.netflix.com/*', '*://*.disneyplus.com/*', '*://*.youtube.com/*'] }).catch(() => []);
  for (const t of tabs) await badgeTab(t.id, t.url).catch(() => {});
}

// Add YouTube videos I open (the option; src/yt_auto.js): `ytAuto` (local storage) the videos it added and the seconds
// he watched each; its one report when no tab shows the video any more. The option holds as Record by itself's: Ukai's
// own box (`youtubeAdd`, off unless ticked), unless Surasura's Settings say on or off (hello's `youtube_add`, kept as
// `surasuraYoutube`).
const fromYoutube = (sender) => !!(sender && sender.tab && typeof sender.tab.id === 'number' && !(sender.frameId > 0) &&
  H.isSiteUrl(sender.url || sender.tab.url, ['youtube.com']));
let ytChain = Promise.resolve();
const ytEnv = {
  now: () => Date.now(),
  get: async (k) => (await chrome.storage.local.get(k))[k],
  set: (k, v) => chrome.storage.local.set({ [k]: v }),
  on: async () => { const l = await chrome.storage.local.get(['youtubeAdd', 'surasuraYoutube']); return A.on(l.youtubeAdd, l.surasuraYoutube); },
  token: async () => (await chrome.storage.local.get('token')).token || null,
  library: async (video) => {
    const hi = await D.hello(deps.fetch);
    if (!hi) return null;
    if (!(hi.contract >= 5)) return { contract: hi.contract };
    const r = await statsFor(Y.watchUrl(video));
    return r.status === 'ok' ? { contract: hi.contract, language: r.stats.language, in: !!r.stats.in_library } : null;
  },
  // (UKAI-CAPTIONS, v11) its page's own captions first — what the hook heard, else the player asked once a video a day
  // (src/yt_captions.js forSend over the tab's content script; the tab's own ad wait is yt_watch.js's) — or the link alone
  add: async (token, url, o) => {
    let caps = null;
    if (o && o.contract >= 11 && typeof o.tab === 'number') {
      const got = await globalThis.UkaiYtCaptions.forSend(ytTabEnv(o.tab), o.video, 'ja', { ask: true }).catch((e) => ({ none: 'error', log: [String(e)] }));
      runLog('bg', 'yt-captions', { video: o.video, got: got.captions ? (got.captions.asr ? 'asr' : 'manual') : got.none,
        lines: got.captions ? got.captions.cues.length : undefined, ladder: (got.log || []).join('; ') || undefined });
      caps = got.captions || null;
    }
    return D.postYoutube(token, [url], deps.fetch, true, caps);
  },
  report: async (token, body) => {
    if (await F.wasStudied(finishEnv, body.video)) body = Object.assign({}, body, { studied: true }); // (v13: kept)
    const r = await D.postWatched(token, body, deps.fetch);
    if (r.status === 'ok' && r.put_back) await S.drop(chrome.storage.session, { site: 'youtube', id: body.video }); // its line: in again
    return r;
  },
  showing: async () => { // (a query that fails throws: no report goes on a guess)
    const tabs = await chrome.tabs.query({ url: ['*://*.youtube.com/*'] });
    return new Set(tabs.map((t) => S.videoOf(t.url || '')).filter((v) => v && v.site === 'youtube').map((v) => v.id));
  },
  locked: (fn) => {
    const p = ytChain.then(() => D.bounded(fn(), LOCK_MS, 'Ukai\'s own state was busy too long'));
    ytChain = p.catch(() => {});
    return p;
  },
};
// A YouTube tab's content script (src/yt_score.js), as the popup's score asks it: its page's facts, what it heard, the
// player asked (CONTRACT.md v10's rung 2, the same once-a-day claim `ytScore`)
const ytTabEnv = (tabId) => {
  const send = (m) => chrome.tabs.sendMessage(tabId, m, { frameId: 0 }).catch(() => null);
  return {
    page: async () => ((await send({ type: 'ytPage' })) || {}).page || null,
    heard: async (l) => ((await send({ type: 'ytHeard', lang: l })) || {}).heard || null,
    ask: (l) => send({ type: 'ytAsk', lang: l }),
    get: async (k) => (await chrome.storage.local.get(k))[k],
    set: (k, v) => chrome.storage.local.set({ [k]: v }),
    now: () => Date.now(),
  };
};
// The watch-time log (src/watch_log.js): `watchLog` (local storage), the sessions open and ended; sent when he leaves a
// video (with the leave's sweep below) and, after a failed report, on the minute's look Ukai already makes.
const WATCH_SITES = { youtube: 'youtube.com', netflix: 'netflix.com', disneyplus: 'disneyplus.com' };
// The finish's record (src/yt_finish.js): 'ytFinish' (local storage), sent at once and on the minute's look
const finishEnv = {
  now: () => Date.now(),
  get: async (k) => (await chrome.storage.local.get(k))[k],
  set: (k, v) => chrome.storage.local.set({ [k]: v }),
  followed: async (video) => !!(((await chrome.storage.local.get('ytAuto')).ytAuto || {})[video]),
  token: async () => (await chrome.storage.local.get('token')).token || null,
  contract: async () => { const hi = await D.hello(deps.fetch); return hi && Number.isFinite(hi.contract) ? hi.contract : null; },
  post: (token, site, video, body) => D.postFinished(token, site, video, body, deps.fetch),
  locked: (fn) => ytEnv.locked(fn),
  log: (ev, data) => runLog('bg', ev, data),
};
const logEnv = {
  now: () => Date.now(),
  get: async (k) => (await chrome.storage.local.get(k))[k],
  set: (k, v) => chrome.storage.local.set({ [k]: v }),
  token: async () => (await chrome.storage.local.get('token')).token || null,
  post: (token, sessions) => D.postWatchLog(token, sessions, deps.fetch),
  locked: (fn) => ytEnv.locked(fn),
};
// a moment after a leave or a closed tab: the page's last seconds land first; then one report each
let ytTimer = null;
function ytSweepSoon() {
  clearTimeout(ytTimer);
  ytTimer = setTimeout(() => {
    Y.sweep(ytEnv).then((r) => r.sent.length && globalThis.UKAI_DEBUG && console.log('[surasura] youtube watched:', r.sent), () => {});
    WL.flush(logEnv).catch(() => {});
  }, 1500);
}
// a tab closed or gone off a video site: its videos are left (their pages' own word may not have come)
async function watchTabGone(tabId) {
  await Y.tabGone(ytEnv, tabId);
  await WL.tabGone(logEnv, tabId);
}

chrome.alarms.create('flush', { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener((a) => {
  if (a.name === 'pair') pairWait();
  if (a.name === 'flush') {
    flushOnce().then((r) => r.sent && globalThis.UKAI_DEBUG && console.log('[surasura] delivered queued subtitles:', r.sent), () => {});
    autoTick();
    badgeAll().catch(() => {});
    Y.sweep(ytEnv).catch(() => {}); // a report Surasura was too busy for, a leave not heard
    WL.flush(logEnv).catch(() => {}); // watch time a failed report left (it waits out its back-off)
    F.send(finishEnv).catch(() => {}); // a finish Surasura didn't take yet (closed: kept a week, its wait growing)
    buildCheck(); // (UKAI-STALE: an older build than the folder's reloads itself)
  }
});
// a tab of his becoming a player: at once, not at the next minute (the waiting window closes, a run stops); his own
// move in the tab a run is using stops that run. No filter argument: Chrome's tabs.onUpdated takes none and throws
// ("This event does not support filters"), which stopped this whole worker from loading. The address is checked here.
chrome.tabs.onUpdated.addListener((id, info) => {
  if (info.url && H.isWatchUrl(info.url)) autoTick();
  if (info.url || info.status === 'loading') lentMoved(id, info.url).catch(() => {}); // no url: a site Ukai can't see
  if (info.url) badgeTab(id, info.url).catch(() => {});
  if (info.url && !H.isSiteUrl(info.url, Object.values(WATCH_SITES))) watchTabGone(id).catch(() => {}); // off the sites
  if (info.url) ytSweepSoon(); // a tab moved off a video Ukai added (its page's own leave may not have been heard)
  // a page's load clears its tab's mark (an in-page move doesn't): set again from the kept figures
  if (info.status === 'complete') chrome.tabs.get(id).then((t) => t.url && badgeTab(id, t.url)).catch(() => {});
});
chrome.tabs.onRemoved.addListener((id) => {
  leaveLent(id, 'stopped (the tab was closed)').catch(() => {});
  watchTabGone(id).catch(() => {}).then(ytSweepSoon);
});
// Surasura's Settings turning Record by itself on (hello's `auto_record`, src/delivery.js; since v6 the box itself)
// starts afresh, as ticking it here does: no back-off left from earlier windows
const turnedOn = (c) => !!c && c.newValue === true && c.oldValue !== true;
chrome.storage.onChanged.addListener((ch, area) => {
  // (v5's say handed over to the box, true both before and after: still on, nothing starts afresh)
  const handedOver = ch.surasuraAuto && ch.surasuraAuto.oldValue === true;
  if (area === 'local' && (turnedOn(ch.surasuraAuto) || (turnedOn(ch.autoRecord) && !handedOver))) {
    chrome.storage.local.remove('autoBackoff').catch(() => {});
  }
  if (area === 'local' && (ch.badge || ch.token)) badgeAll().catch(() => {}); // the setting, or connected / not
});
chrome.windows.onRemoved.addListener((windowId) => autoSerial(async () => {
  const w = await autoEnv.get('auto');
  if (!w || w.windowId !== windowId) return; // any other window: nothing to ask
  const next = await A.windowGone(autoEnv, windowId, await autoEnv.result());
  if (next) globalThis.UKAI_DEBUG && console.log('[surasura] record by itself: window gone, next look after', new Date(next.nextAt).toLocaleTimeString());
}).catch(() => {}));
// The build running against the folder's (src/build.js, UKAI-STALE): at each start of this worker, each minute's look
// and each hello that brings Surasura's word of a new one ('surasuraBuild'); a reload asked once a build, never under a run
const buildEnv = {
  loaded: () => chrome.runtime.getManifest().version,
  disk: async () => (await (await fetch(chrome.runtime.getURL('manifest.json'), { cache: 'no-store' })).json()).version,
  said: async () => (await chrome.storage.local.get('surasuraBuild')).surasuraBuild || null,
  unpacked: async () => (await chrome.management.getSelf()).installType === 'development',
  busy: async () => takingOver || capturing.size > 0 || opening.size > 0 || B.running(chrome),
  get: async (k) => (await chrome.storage.local.get(k))[k],
  set: (k, v) => chrome.storage.local.set({ [k]: v }),
  reload: () => chrome.runtime.reload(),
  now: () => Date.now(),
};
function buildCheck() {
  B.check(buildEnv).then((did) => {
    if (did !== 'same') runLog('bg', 'build', { did, running: chrome.runtime.getManifest().version });
  }).catch(() => {});
}
chrome.storage.onChanged.addListener((ch, area) => { if (area === 'local' && ch.surasuraBuild) buildCheck(); });
buildCheck();
chrome.runtime.onStartup.addListener(() => {
  flushOnce().catch(() => {});
  Y.restarted(ytEnv).catch(() => {}).then(() => WL.restarted(logEnv)).catch(() => {}).then(ytSweepSoon); // (tabs from before are gone)
});
