// Isolated-world content script: collects subtitle files the page hook reports, parses them, and answers the popup.
(() => {
  const P = self.SurasuraParsers;
  const S = self.SurasuraSite;
  const log = (...a) => globalThis.UKAI_DEBUG && console.log('[surasura]', ...a);

  const tracks = new Map(); // key -> {key, videoId, language, cues:Map(start|text -> cue), files, seen}
  const urlLang = {}; // url without query -> language (from the Netflix manifest)
  let playlists = []; // Disney+ master playlist subtitle entries
  let metaCache = { videoId: null, info: null };

  const currentId = () => S.videoId(location.href);

  function langFor(url, parsed) {
    const base = url.split('?')[0];
    if (urlLang[base]) return P.normLang(urlLang[base]);
    if (parsed.language) return parsed.language;
    for (const pl of playlists) {
      const dir = pl.uri && pl.uri.replace(/[^/]*$/, '').replace(/^\.?\//, '');
      if (dir && base.includes(dir)) return pl.language;
    }
    const m = base.match(/[/_.-](ja|zh|ko|en|es|fr|de|pt|it)(?:[-_][A-Za-z]{2,4})?[/_.-]/);
    if (m) return m[1];
    return P.guessLanguage(parsed.cues);
  }

  function onText(msg) {
    const id = currentId();
    if (!id) return;
    if (msg.format === 'm3u8-subs') {
      playlists = P.parseSubtitlePlaylist(msg.body);
      log('subtitle playlist seen:', playlists.map((p) => p.language).join(', '));
      return;
    }
    const parsed = P.parseAny(msg.body);
    if (!parsed || !parsed.cues.length) return;
    const key = id + '|' + S.trackKey(msg.url);
    let tr = tracks.get(key);
    if (!tr) {
      tr = { key, videoId: id, language: null, cues: new Map(), files: 0, seen: 0 };
      tracks.set(key, tr);
    }
    tr.files++;
    tr.seen = Date.now();
    tr.language = langFor(msg.url, parsed) || tr.language;
    for (const c of parsed.cues) tr.cues.set(c[0] + '|' + c[2], c);
    log(`subtitle ${parsed.format} from ${msg.url.slice(0, 90)}: ${parsed.cues.length} cues, lang=${tr.language || '?'}, track now ${tr.cues.size} cues in ${tr.files} file(s)`,
      parsed.timestampMap ? '(' + parsed.timestampMap + ')' : '');
  }

  // commands to the page-world player bridge (src/bridge.js)
  let seq = 0;
  const pending = new Map();
  function callPage(op, args) {
    return new Promise((resolve) => {
      const id = ++seq;
      const timer = setTimeout(() => { pending.delete(id); resolve({ error: 'the page did not answer' }); }, 8000);
      pending.set(id, (m) => { clearTimeout(timer); resolve(m); });
      window.postMessage({ source: 'surasura-cmd', id, op, args }, '*');
    });
  }

  // The show's artwork as the page shows it (og:image), <= 400 KB, base64; null when it can't be had.
  async function getCover() {
    // the title's own artwork from the player's metadata; the page's generic og:image is not used
    const pm = await callPage('meta');
    const coverUrl = pm.result && pm.result.coverUrl;
    const fail = (why) => { log('cover not sent:', why); return { cover: null, why }; };
    if (!coverUrl) return fail('the player data has no artwork url' + (pm.error ? ' (' + pm.error + ')' : ''));
    try {
      const r = await fetch(new URL(coverUrl, location.href).href);
      if (!r.ok) return fail('image request gave HTTP ' + r.status);
      let blob = await r.blob();
      if (blob.size > 400000 || !/^image\/(jpeg|png)$/.test(blob.type)) {
        const bmp = await createImageBitmap(blob);
        const cv = document.createElement('canvas');
        cv.width = Math.min(480, bmp.width); cv.height = Math.round((bmp.height * cv.width) / bmp.width);
        cv.getContext('2d').drawImage(bmp, 0, 0, cv.width, cv.height);
        blob = await new Promise((res) => cv.toBlob(res, 'image/jpeg', 0.8));
      }
      if (!blob || blob.size > 400000) return fail('image still over 400 KB');
      const b64 = await new Promise((res, rej) => {
        const fr = new FileReader();
        fr.onload = () => res(String(fr.result).split(',')[1]);
        fr.onerror = rej;
        fr.readAsDataURL(blob);
      });
      log('cover: ' + Math.round(blob.size / 1024) + ' KB from ' + coverUrl.slice(0, 80));
      return { cover: b64 };
    } catch (e) {
      return fail('could not fetch the image from the page (' + e.message + ')');
    }
  }

  // Watch time (src/watch_log.js; CONTRACT.md v5 § POST /v1/watch-log): the seconds the episode plays here, heard, from
  // the video's own events — no timer, nothing per frame — told to the background when the tab hides and once when he
  // leaves it (another episode, the page gone). Only a Japanese one: a Japanese subtitle this page loaded for it, or
  // (Netflix) Japanese audio as its player says, asked at the episode's start and again while unknown (3 at most). The
  // background never counts a run's own tab.
  const W = self.UkaiWatchLog;
  let ws = null; // {id, start, m, audio, asks, cid, heard}
  const mainVideo = () => Array.from(document.querySelectorAll('video'))
    .sort((a, b) => b.videoWidth * b.videoHeight - a.videoWidth * a.videoHeight)[0] || null;
  const wsJa = () => ws.audio === 'ja' || Array.from(tracks.values()).some((t) => t.videoId === ws.id && t.language === 'ja');
  function wsHand(done) {
    if (!ws) return;
    const v = mainVideo();
    if (!done && !wsJa()) { ws.m.mark(Date.now(), W.counting(v, false), v); return; } // (not known Japanese yet: its seconds wait)
    const s = ws.m.take(Date.now(), !done && W.counting(v, false), v);
    if ((s > 0 || done) && wsJa()) {
      try {
        chrome.runtime.sendMessage({ type: 'watched', site: S.site, video: ws.id, language: 'ja', start: ws.start, seconds: s, ended: false, done: !!done }).catch(() => {});
      } catch (e) { /* Ukai reloaded: this page is cut off */ }
    }
    if (done) { if (ws.cid) pending.delete(ws.cid); ws = null; }
  }
  // Netflix's own audio track (no wait: an answer that never comes leaves it unknown); asked again at the episode's
  // next `playing` while unknown (its player may not have it at the first event), three times at most
  function wsAudio() {
    if (S.site !== 'netflix' || !ws || ws.audio !== null || ws.asks >= 3 || pending.has(ws.cid)) return; // (one ask at a time)
    const id = ws.id;
    const cid = ws.cid = ++seq;
    ws.asks++;
    pending.set(cid, (r) => { if (ws && ws.id === id) ws.audio = P.normLang(String((r && r.result) || '')) || null; });
    window.postMessage({ source: 'surasura-cmd', id: cid, op: 'audio' }, '*');
  }
  function wsSync() {
    const id = currentId();
    if (id === (ws && ws.id)) return;
    wsHand(true);
    if (!id) return;
    ws = { id, start: Date.now(), m: W.meter(), audio: null, asks: 0, cid: 0, heard: null };
    wsAudio();
  }
  function wsMedia(ev) {
    const t = ev.target;
    if (ev.type === 'volumechange' && ws && t && (!t.muted && t.volume > 0) === ws.heard) return; // (a slider's drag)
    const v = mainVideo();
    if (!v || t !== v) return;
    wsSync();
    if (!ws) return;
    ws.heard = !v.muted && v.volume > 0;
    if (ev.type === 'playing') wsAudio();
    ws.m.mark(Date.now(), W.counting(v, false), v);
  }
  for (const name of W.EVENTS) document.addEventListener(name, wsMedia, true); // (media events don't bubble)
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') wsHand(false); });
  window.addEventListener('pagehide', () => wsHand(true));

  window.addEventListener('message', (ev) => {
    if (ev.source === window && ev.data && ev.data.source === 'surasura-reply') {
      const f = pending.get(ev.data.id);
      if (f) { pending.delete(ev.data.id); f(ev.data); }
      return;
    }
    if (ev.source !== window || !ev.data || ev.data.source !== 'surasura-hook') return;
    try {
      if (ev.data.kind === 'text') onText(ev.data);
      else if (ev.data.kind === 'tracks') {
        Object.assign(urlLang, ev.data.map);
        log('manifest timed-text tracks:', Array.from(new Set(Object.values(ev.data.map))).join(', '));
      }
    } catch (e) {
      globalThis.UKAI_DEBUG && console.warn('[surasura] failed to handle subtitle message', e);
    }
  });

  // The title block is only visible while the player controls are showing, so remember it.
  function pollMeta() {
    const id = currentId();
    if (!id) return;
    if (metaCache.videoId !== id) metaCache = { videoId: id, info: null };
    try {
      const t = S.readTitle(document);
      if (t) {
        const ep = P.parseEpisodeInfo(t.parts);
        const info = t.film
          ? { title: t.parts[0], show: null, season: null, episode: null }
          : { title: ep.title || t.parts[t.parts.length - 1] || null, show: t.show, season: ep.season, episode: ep.episode };
        if (JSON.stringify(info) !== JSON.stringify(metaCache.info)) log('title info:', JSON.stringify(info));
        metaCache.info = info;
      }
    } catch (e) { /* ignore */ }
  }
  setInterval(pollMeta, 2000);

  function state() {
    const id = currentId();
    pollMeta();
    const info = (metaCache.videoId === id && metaCache.info) || null;
    const list = Array.from(tracks.values())
      .filter((t) => t.videoId === id)
      .map((t) => ({ key: t.key, language: t.language, count: t.cues.size, files: t.files, seen: t.seen }))
      .sort((a, b) => (isWanted(b.language) - isWanted(a.language)) || b.seen - a.seen);
    return {
      site: S.site, videoId: id, url: location.href,
      docTitle: S.cleanDocTitle(document.title),
      info, tracks: list,
    };
  }
  const isWanted = (l) => (l === 'ja' || l === 'zh' ? 1 : 0);

  function cuesOf(key) {
    const tr = tracks.get(key);
    return tr ? Array.from(tr.cues.values()).sort((a, b) => a[0] - b[0]) : null;
  }

  // Record by itself: what to press, on the page of the window Ukai opened (the background sends it, and `null` to take
  // it away once the press came). A bar of its own, outside the page's styles.
  function notice(text) {
    const old = document.getElementById('ukai-notice');
    if (old) old.remove();
    if (!text) return;
    const host = document.createElement('div');
    host.id = 'ukai-notice';
    host.style.cssText = 'all:initial;position:fixed;top:0;left:0;right:0;z-index:2147483647';
    const bar = document.createElement('div');
    bar.textContent = text;
    bar.style.cssText = 'margin:12px auto;max-width:720px;padding:12px 16px;border-radius:10px;background:#1a1203;' +
      'color:#f5b73b;border:2px solid #f5b73b;font:600 15px/1.45 "Segoe UI",system-ui,sans-serif;text-align:center';
    host.attachShadow({ mode: 'closed' }).appendChild(bar);
    document.documentElement.appendChild(host);
  }

  // his last click or key in this page: only the browser's own (trusted) events, never the walk's player commands. The
  // background asks when the page's address changes during a run: a move right after one is his (src/background.js)
  let input = null;
  const hand = (e) => { if (e.isTrusted) input = Date.now(); };
  window.addEventListener('pointerdown', hand, true);
  window.addEventListener('keydown', hand, true);

  chrome.runtime.onMessage.addListener((m, _s, reply) => {
    if (m && m.type === 'getState') reply(state());
    else if (m && m.type === 'lastInput') reply({ ago: input === null ? null : Date.now() - input });
    else if (m && m.type === 'notice') { notice(m.text); reply({ ok: true }); }
    else if (m && m.type === 'getCues') reply({ cues: cuesOf(m.key) });
    else if (m && m.type === 'player') {
      if (m.op === 'hideUi') notice(null); // the notice is outside the page's body: never in a clip
      callPage(m.op, m.args).then(reply);
      return true;
    }
    else if (m && m.type === 'getMeta') { callPage('meta').then((r) => { if (r.error) log('meta not available:', r.error); reply({ meta: r.result || null, error: r.error || null }); }); return true; }
    else if (m && m.type === 'getCover') { getCover().then(reply); return true; }
    return false;
  });

  log('content script ready on', location.hostname);
  // a new page in this tab (this script runs once per page, top frame only; a page the back button brings back whole
  // runs it no more, so that is told too): the background tells a page a run's walk opened from one it did not, in the
  // tab a run is using (src/background.js docStarted)
  const docStart = (restored) => {
    try { chrome.runtime.sendMessage({ type: 'docStart', url: location.href, restored }).catch(() => {}); } catch (e) { /* Ukai reloaded */ }
  };
  docStart(false);
  window.addEventListener('pageshow', (e) => { if (e.persisted) docStart(true); });
})();
