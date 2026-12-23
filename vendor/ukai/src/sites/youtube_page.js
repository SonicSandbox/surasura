// YouTube watch pages, in the page's own world (MAIN): the player's own data for the video on the page (no request of
// Ukai's), summed up for the audio rule (src/yt_auto.js) and handed to Ukai's content script (src/yt_watch.js) by a
// window message. YouTube swaps videos without a new page: read again at each of its own navigations and player
// updates, until the player's data is this video's.
(function () {
  // Ukai's two functions, taken before any of YouTube's own scripts run (document_start), and the name gone from the
  // page: the page never sees or changes them
  const { summary, audioOf } = self.UkaiYtAuto;
  try { delete self.UkaiYtAuto; } catch (e) { /* kept: frozen, and only read here */ }
  const C = self.UkaiYtCaptions; // (src/yt_captions.js: its rules for a caption answer's address and the track to ask)
  try { delete self.UkaiYtCaptions; } catch (e) { /* kept: frozen, and only read here */ }
  const idOf = () => {
    try {
      const u = new URL(location.href);
      return u.pathname === '/watch' ? u.searchParams.get('v') : null;
    } catch (e) { return null; }
  };
  let told = null; // the video already told for this page

  function look() {
    const id = idOf();
    if (!id || id === told) return true;
    let s = null;
    try {
      const p = document.getElementById('movie_player');
      if (p && typeof p.getPlayerResponse === 'function') s = summary(p.getPlayerResponse(), id);
      if (!s) s = summary(self.ytInitialPlayerResponse, id); // the first page's data, before the player has its own
    } catch (e) { s = null; }
    if (!s) return false;
    told = id;
    window.postMessage({ ukai: 'yt-page', video: id, audio: audioOf(s), length: s.length }, location.origin);
    return true;
  }

  // a few tries, half a second apart: the player takes a moment to hold the new video's data
  let timer = null;
  function soon() {
    clearTimeout(timer);
    let n = 0;
    const again = () => { if (!look() && ++n < 20) timer = setTimeout(again, 500); };
    again();
  }
  document.addEventListener('yt-navigate-finish', soon);
  document.addEventListener('yt-player-updated', soon);
  document.addEventListener('DOMContentLoaded', soon);

  // Ukai's score (CONTRACT.md v10): two commands from Ukai's own world on this page (src/yt_watch.js), sent only when the
  // learner opened Ukai's popup on this tab. `page`: the facts its ladder reads (live, the audio rule, the caption
  // tracks). `captions` (rung 2): the player asked to load its track in the library's language — the one request a CC
  // press makes, made by the player itself — heard by src/hook.js, then his caption state put back (off again, or the
  // track he had); the caption window hidden meanwhile (never the video). A player without that API gives nothing.
  const WAIT_MS = 4000; // the player's caption answer, heard by the hook, within this
  const HIDE = '.ytp-caption-window-container, .caption-window { visibility: hidden !important; }';
  const responseOf = (id) => {
    const ok = (pr) => (pr && pr.videoDetails && pr.videoDetails.videoId === id ? pr : null);
    let pr = null;
    try {
      const p = document.getElementById('movie_player');
      if (p && typeof p.getPlayerResponse === 'function') pr = ok(p.getPlayerResponse());
    } catch (e) { pr = null; }
    return pr || ok(self.ytInitialPlayerResponse);
  };
  const tracksOf = (pr) => {
    const t = (((pr && pr.captions) || {}).playerCaptionsTracklistRenderer || {}).captionTracks;
    return Array.isArray(t) ? t.filter((x) => x && typeof x.languageCode === 'string') : [];
  };
  function facts() {
    const id = idOf();
    const pr = id && responseOf(id);
    const s = pr ? summary(pr, id) : null;
    if (!s) return null;
    // ... and the video's own facts the player holds, for its transcript's header (UKAI-CAPTIONS): its title, its channel,
    // the day it went up and its length — yt-dlp's `title`, `channel`, `upload_date`, `duration`, from the same data
    const d = pr.videoDetails, mf = (pr.microformat || {}).playerMicroformatRenderer || {};
    const day = [mf.publishDate, mf.uploadDate].map((x) => (typeof x === 'string' ? x.slice(0, 10) : '')).find((x) => /^\d{4}-\d{2}-\d{2}$/.test(x));
    return {
      video: id, live: s.live, audio: audioOf(s), tracks: tracksOf(pr).map((t) => ({ lang: t.languageCode, asr: t.kind === 'asr' })),
      title: typeof d.title === 'string' ? d.title : '', channel: typeof d.author === 'string' ? d.author : '',
      published: day || null, seconds: Number(d.lengthSeconds) || null,
    };
  }
  // YouTube's saved caption choice (localStorage): CC on or off for the next video, and the language it last showed
  const SAVED = ['yt-player-caption-persistence', 'yt-player-caption-sticky-language'];
  function putBack(saved) {
    for (const [k, v] of saved) {
      if (v === undefined) continue; // (unreadable before: left alone)
      try { if (v === null) localStorage.removeItem(k); else if (localStorage.getItem(k) !== v) localStorage.setItem(k, v); } catch (e) { /* storage refused */ }
    }
  }
  // His captions as he had them, looked at again once the player settled (UKAI-CAPTIONS: the automatic add asks while he
  // watches): never left on when he had them off — a caption answer that came late, or a put-back that threw, turned
  // off again — and his own track back when he had one. Only while the tab still shows the video asked for.
  const SETTLE_MS = [600, 2000];
  function settle(p, had, id) {
    if (idOf() !== id) return;
    let now = null;
    try { now = p.getOption('captions', 'track'); } catch (e) { now = null; }
    const on = !!(now && typeof now === 'object' && Object.keys(now).length);
    try {
      if (!had && on) p.unloadModule('captions');
      else if (had && (!on || (had.languageCode && now.languageCode !== had.languageCode))) p.setOption('captions', 'track', had);
    } catch (e) { /* the player refused: nothing more to try */ }
  }
  async function captions(lang) {
    const id = idOf();
    const p = document.getElementById('movie_player');
    if (!id || !p || ['getPlayerResponse', 'getOption', 'setOption', 'loadModule', 'unloadModule'].some((f) => typeof p[f] !== 'function')) {
      return { asked: false, why: 'no player API' };
    }
    const pr = responseOf(id);
    if (!pr) return { asked: false, why: 'not ready' };
    if (pr.videoDetails.isLive === true || pr.videoDetails.isUpcoming === true) return { asked: false, why: 'live' };
    // An ad playing: the player is on the ad's video, so an ask now would load the ad's captions (the probe, 12-17)
    if (p.classList && p.classList.contains('ad-showing')) return { asked: false, why: 'ad' };
    const t = C.pick(tracksOf(pr), lang);
    if (!t) return { asked: false, why: 'no track' };
    let before = null;
    try { before = p.getOption('captions', 'track'); } catch (e) { before = null; }
    // The learner's track, whatever its shape (a translation may carry no top-level languageCode): any non-empty one
    const had = before && typeof before === 'object' && Object.keys(before).length ? before : null;
    // ... and YouTube's own saved choice, which the ask turns to CC on (the probe, 12-17): put back below as it was
    const saved = SAVED.map((k) => { try { return [k, localStorage.getItem(k)]; } catch (e) { return [k, undefined]; } });
    const style = document.createElement('style');
    style.textContent = HIDE;
    (document.head || document.documentElement).appendChild(style);
    let stop = () => {};
    const heard = new Promise((done) => {
      const on = (ev) => {
        const d = ev.data;
        if (ev.source !== window || !d || d.source !== 'surasura-hook' || d.kind !== 'timedtext') return;
        const k = C.trackOf(d.url);
        if (k && k.video === id && !k.tlang && C.langIs(k.lang, lang)) done(true);
      };
      const timer = setTimeout(() => done(false), WAIT_MS);
      window.addEventListener('message', on);
      stop = () => { clearTimeout(timer); window.removeEventListener('message', on); };
    });
    let got = false, why = null, restored = false;
    try {
      p.loadModule('captions');
      p.setOption('captions', 'track', t.kind === 'asr' ? { languageCode: t.languageCode, kind: 'asr' } : { languageCode: t.languageCode });
      got = await heard;
    } catch (e) { why = String((e && e.message) || e); }
    stop();
    try {
      if (had) p.setOption('captions', 'track', had);
      else p.unloadModule('captions');
      restored = true;
    } catch (e) { restored = false; }
    putBack(saved);
    setTimeout(() => putBack(saved), 1000); // (the player may write its choice again after the unload settles)
    for (const ms of SETTLE_MS) setTimeout(() => settle(p, had, id), ms);
    setTimeout(() => style.remove(), 300); // (the player's own redraw first: no flash of the track going)
    return { asked: true, heard: got, restored, why };
  }
  const OPS = { page: () => facts(), captions: (a) => captions(String((a && a.lang) || '')) };
  window.addEventListener('message', async (ev) => {
    const d = ev.data;
    if (ev.source !== window || !d || d.source !== 'surasura-cmd' || !Object.prototype.hasOwnProperty.call(OPS, d.op)) return;
    let result = null, error;
    try { result = await OPS[d.op](d.args || {}); } catch (e) { error = String((e && e.message) || e); }
    window.postMessage({ source: 'surasura-reply', id: d.id, result: result === undefined ? null : result, error }, location.origin);
  });
})();
