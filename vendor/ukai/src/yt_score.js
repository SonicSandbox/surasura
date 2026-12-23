// YouTube watch pages, in Ukai's own world: Ukai's score (CONTRACT.md v10; the ladder: src/yt_captions.js). The caption
// answers the page hook heard (src/hook.js: YouTube's own /api/timedtext, no request of Ukai's), parsed and kept per
// video for the popup — the last few videos only, a translated track (`tlang`) never; and the popup's asks, from Ukai's
// popup and its background only (never another page): the player's facts (`ytPage`), what was heard (`ytHeard`), the player asked for its
// captions (`ytAsk`, rung 2: src/sites/youtube_page.js `captions`). Nothing is put on YouTube's page.
(function () {
  const idOf = () => {
    try {
      const u = new URL(location.href);
      const v = u.pathname === '/watch' ? u.searchParams.get('v') : null;
      return v && /^[\w-]{11}$/.test(v) ? v : null;
    } catch (e) { return null; }
  };
  const C = self.UkaiYtCaptions, P = self.SurasuraParsers;
  const HEARD_VIDEOS = 5;
  const heard = new Map(); // video -> [{lang, asr, cues}], the latest heard video last
  let seq = 0;
  const waiting = new Map();
  function callPage(op, args) {
    return new Promise((resolve) => {
      const id = 'yt' + ++seq;
      const timer = setTimeout(() => { waiting.delete(id); resolve({ error: 'the page did not answer' }); }, 8000);
      waiting.set(id, (m) => { clearTimeout(timer); resolve(m); });
      window.postMessage({ source: 'surasura-cmd', id, op, args }, location.origin);
    });
  }
  window.addEventListener('message', (ev) => {
    const d = ev.data;
    if (ev.source !== window || !d) return;
    if (d.source === 'surasura-reply') {
      const f = waiting.get(d.id);
      if (f) { waiting.delete(d.id); f(d); }
      return;
    }
    if (d.source !== 'surasura-hook' || d.kind !== 'timedtext') return;
    const k = C.trackOf(d.url);
    if (!k || k.tlang) return; // a translated track never counts
    const parsed = P.parseYouTube(d.body);
    if (!parsed || !parsed.cues.length) return;
    const list = (heard.get(k.video) || []).filter((t) => !(t.lang === k.lang && t.asr === k.asr));
    list.push({ lang: k.lang, asr: k.asr, cues: parsed.cues });
    heard.delete(k.video);
    heard.set(k.video, list);
    for (const v of Array.from(heard.keys()).slice(0, -HEARD_VIDEOS)) heard.delete(v);
  });
  // the best track heard for the page's video in `lang`, with the script its text reads in (`script`: ja / zh / en or
  // null, parsers.guessLanguage) — a creator's English filed as Japanese never goes as Japanese (UKAI-CAPTIONS)
  const heardNow = (lang) => {
    const b = C.best(heard.get(idOf()) || [], lang);
    return b && Object.assign(b, { script: P.guessLanguage(b.cues) });
  };
  try {
    chrome.runtime.onMessage.addListener((m, sender, reply) => {
      if (!m || (sender && sender.tab)) return false; // Ukai's popup only
      if (m.type === 'ytPage') { callPage('page').then((r) => reply({ page: r.result || null })); return true; }
      if (m.type === 'ytHeard') { reply({ heard: heardNow(String(m.lang || '')) }); return false; }
      if (m.type === 'ytAsk') {
        callPage('captions', { lang: String(m.lang || '') }).then((r) => {
          const a = r.result || { asked: false, why: r.error || 'no answer' };
          reply(Object.assign({}, a, { heard: heardNow(String(m.lang || '')) }));
        });
        return true;
      }
      return false;
    });
  } catch (e) { /* Ukai reloaded: this page is cut off */ }
})();
