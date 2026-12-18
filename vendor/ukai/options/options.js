const el = (id) => document.getElementById(id);
const Q = self.UkaiHint;
async function show() {
  const { token } = await chrome.storage.local.get('token');
  // not connected: the popup's own Connect box below says it, and connects from here (UKAI-TIDY Q5)
  el('state').replaceChildren(...(token
    ? [document.createTextNode('🔗 Connected'), Q.mark('The key Surasura gave is kept only in this browser and sent only to Surasura on this computer (127.0.0.1).')]
    : []));
  el('state').hidden = !token;
  el('forget').hidden = !token;
}
el('forget').onclick = async () => {
  await chrome.storage.local.remove('token');
  el('msg').replaceChildren(document.createTextNode('Disconnected here'), Q.mark('Surasura keeps its side until you press Forget Ukai there.'));
  show();
};
// Record by itself and Add YouTube videos I open: Ukai's own tick (off unless ticked). With a Surasura of contract 6 the
// three boxes are the same as its Settings, the newer change winning (src/delivery.js SYNC): a tick here is kept with
// its time and sent at once through hello. An older Surasura's say (hello's auto_record / youtube_add, kept as
// `surasuraAuto` / `surasuraYoutube`) shows in the box, which can't be changed here then.
const SAME = ' The same in Surasura\'s Settings (the Ukai row): change it here or there.';
const WHAT = 'When Surasura waits for clips, Ukai opens its own window, never while you watch a video. One click on Ukai\'s icon there records them all.' + SAME;
const YT_WHAT = 'A Japanese video you open on YouTube goes into Surasura with its transcript (after Surasura\'s YouTube risk OK). Left within 2 minutes: Surasura takes it out again (its rule: Settings, the Ukai row).' + SAME;
// a tick here: the box and its change time, then hello (Surasura's newer change wins; offline, the next hello sends it)
async function ticked(key, value) {
  await chrome.storage.local.set({ [key]: value, [key + 'At']: Date.now() });
  self.SurasuraDelivery.hello(fetch).catch(() => null);
}
async function showSay(box, label, own, say, words, what) {
  const l = await chrome.storage.local.get([own, say]);
  const fromSurasura = typeof l[say] === 'boolean';
  el(box).checked = fromSurasura ? l[say] : !!l[own]; // as src/auto.js's on()
  el(box).disabled = fromSurasura;
  const parts = [document.createTextNode(words), Q.mark(what)];
  if (fromSurasura) {
    const tag = Object.assign(document.createElement('span'), { className: 'tag', textContent: 'set in Surasura' });
    tag.dataset.hint = 'Change it in Surasura: Settings, the Ukai row.';
    tag.tabIndex = 0; // its line reachable by keyboard too
    parts.push(tag);
  }
  el(label).replaceChildren(...parts);
}
const showAuto = () => showSay('autoRecord', 'autoLabel', 'autoRecord', 'surasuraAuto', '🎬 Record by itself', WHAT);
const showYoutube = () => showSay('youtubeAdd', 'youtubeLabel', 'youtubeAdd', 'surasuraYoutube', '▶ Add YouTube videos I open', YT_WHAT);
el('youtubeAdd').onchange = () => ticked('youtubeAdd', el('youtubeAdd').checked);
// Ticking it again starts afresh: no back-off left from earlier windows.
el('autoRecord').onchange = async () => {
  await chrome.storage.local.remove('autoBackoff');
  await ticked('autoRecord', el('autoRecord').checked);
};
// The % on Ukai's icon (the episode line's, src/stats.js): on unless turned off here.
const BADGE = 'On a Netflix, Disney+ or YouTube video in Surasura: its % known, in Surasura\'s colours.' + SAME;
async function showBadge() {
  el('badge').checked = self.UkaiStats.badgeOn(await chrome.storage.local.get('badge'));
  el('badgeLabel').replaceChildren(document.createTextNode('% known on Ukai\'s icon'), Q.mark(BADGE));
}
el('badge').onchange = () => ticked('badge', el('badge').checked);
// Surasura's YouTube risk OK (CONTRACT.md v8): its own setting, read and set over the pairing — Ukai keeps no copy, and
// the box's words and ? are Surasura's own downloader's. Shown only while Surasura answers for it (paired, running, v8);
// read again whenever this page comes back into view (no timer).
const RISK_SAME = '\nThe same tick as Surasura\'s YouTube downloader: change it here or there.';
let riskAsk = 0; // only the latest read or set applies (a slow read never undoes a tick)
async function showRisk() {
  const mine = ++riskAsk;
  const { token } = await chrome.storage.local.get('token').catch(() => ({}));
  const r = token ? await self.SurasuraDelivery.youtubeRisk(token, fetch).catch(() => null) : null;
  if (mine !== riskAsk) return;
  if (!r || r.status !== 'ok') { el('riskRow').hidden = el('riskNote').hidden = true; return; }
  el('risk').checked = r.ticked;
  el('riskLabel').replaceChildren(document.createTextNode(r.words), Q.mark((r.tip || '') + RISK_SAME));
  el('riskRow').hidden = false;
  el('riskNote').textContent = r.note || ''; // what the OK is for, in Surasura's own words (its tip's line)
  el('riskNote').hidden = !r.note;
}
el('risk').onchange = async () => {
  const want = el('risk').checked;
  el('risk').disabled = true;
  riskAsk++;
  const { token } = await chrome.storage.local.get('token').catch(() => ({}));
  const r = await self.SurasuraDelivery.youtubeRisk(token, fetch, want).catch(() => null);
  riskAsk++; // a read sent while this set ran is older than its answer
  el('risk').disabled = false;
  if (r && r.status === 'ok') {
    el('risk').checked = r.ticked;
    el('riskMsg').replaceChildren();
    if (r.ticked) chrome.runtime.sendMessage({ type: 'riskTicked' }).catch(() => {}); // refused adds asked again
    return;
  }
  el('risk').checked = !want; // not kept (or not known): then the box reads what Surasura holds
  showRisk();
  el('riskMsg').replaceChildren(document.createTextNode(r && r.status === 'offline' ? '⏳ Surasura isn\'t running' : '✗ Surasura didn\'t take it'),
    ...(r && r.why ? [Q.mark(r.why)] : []));
};
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') showRisk(); });
chrome.storage.onChanged.addListener((ch) => {
  if ('badge' in ch) showBadge();
  if ('token' in ch) { show(); showRisk(); } // paired, or a 401 removed it
  if ('autoRecord' in ch || 'surasuraAuto' in ch) showAuto();
  if ('youtubeAdd' in ch || 'surasuraYoutube' in ch) showYoutube();
});
// The run log (src/background.js runLog): what the last runs did, as plain lines, to paste to whoever helps
const LOG_WHAT = 'What Ukai\'s last recordings did, step by step: each line\'s start, stop and reason, and each address change of the tab. Paste it to whoever helps. Episode ids and Netflix / Disney+ paths only; never your other sites.';
function logText(entries, version) {
  const two = (n, w) => String(n).padStart(w || 2, '0');
  const when = (t) => { const d = new Date(t); return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())}.${two(d.getMilliseconds(), 3)}`; };
  const rest = (e) => Object.keys(e).filter((k) => !['t', 'src', 'ev'].includes(k) && e[k] !== undefined)
    .map((k) => `${k}=${typeof e[k] === 'object' ? JSON.stringify(e[k]) : e[k]}`).join(' ');
  return [`Ukai ${version} run log, copied ${when(Date.now())}, ${entries.length} entries`]
    .concat(entries.map((e) => `${when(e.t)} ${e.src} ${e.ev} ${rest(e)}`.trimEnd())).join('\n');
}
el('copyLog').after(Q.mark(LOG_WHAT));
el('copyLog').onclick = async () => {
  const { runLog } = await chrome.storage.local.get('runLog');
  // in time order: the recorder's entries keep their own time and may land a moment after the background's
  const entries = (Array.isArray(runLog) ? runLog : []).slice().sort((a, b) => (a.t || 0) - (b.t || 0));
  if (!entries.length) return void el('logMsg').replaceChildren(document.createTextNode('No run yet'));
  try {
    await navigator.clipboard.writeText(logText(entries, chrome.runtime.getManifest().version));
    el('logMsg').replaceChildren(document.createTextNode(`✓ Copied (${entries.length} lines)`));
  } catch (e) {
    el('logMsg').replaceChildren(document.createTextNode('✗ Couldn\'t copy'), Q.mark(String((e && e.message) || e)));
  }
};
initPair(); // Connect, as in the popup (the ask runs in the background: this page may close meanwhile)
show();
showBadge();
showAuto();
showYoutube();
showRisk();
self.SurasuraDelivery.hello(fetch).catch(() => null); // Surasura's say, fresh (the change above redraws the box)
