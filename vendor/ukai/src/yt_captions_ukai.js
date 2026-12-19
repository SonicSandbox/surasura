// Ukai's score on YouTube (CONTRACT.md v10): where a video's caption text comes from, each rung only when the one before
// gave nothing — (1) the /api/timedtext answer the page's player already loaded (src/hook.js heard it: no request);
// (2) at the popup's open, on that tab only, the player asked to load its track in the library's language (the manual
// track before `asr`), the learner's caption state put back after (src/sites/youtube_page.js `captions`): once per video
// a day (`ytScore` in chrome.storage.local), never for a live stream; (3) Surasura's own downloader, only for a video
// whose page data says its audio is Japanese (src/yt_auto.js audioOf). A translated track (`tlang`) never counts.
// The same rungs give a Send its captions (`forSend`, CONTRACT.md v11: written by Surasura with no download).
// Pure logic, loaded in three places: the popup (the ladder), the YouTube page's Ukai world (what the hook heard) and
// its MAIN world (src/sites/youtube_page.js takes it, then the name is gone from the page).
// The Ukai world loads it as src/yt_captions_ukai.js, a byte-for-byte copy: Chromium injects a file once a frame,
// whichever world asks first (the probe, 12-17); test/pack.test.js keeps the two equal.
//
// env = {
//   page() -> {video, live, audio, tracks: [{lang, asr}]} | null   // the player's own data for the tab's video
//   heard(lang) -> {lang, asr, cues} | null                        // rung 1: what the hook heard in that language
//   ask(lang) -> {asked, heard?, restored, why}                     // rung 2: the player asked (src/sites/youtube_page.js)
//   open() -> bool                                                  // the popup is still open
//   get(key), set(key, value), now() -> ms                          // local storage: 'ytScore' {video: askedAt}
// }
(function (root) {
  const DAY = 24 * 60 * 60 * 1000;
  const KEPT = 200; // videos whose ask is remembered (the oldest go first)
  const ID = /^[\w-]{11}$/;

  // 'ja-JP', 'zh-Hans' -> is it `lang`'s?
  const langIs = (code, lang) => typeof code === 'string' && !!lang && code.toLowerCase().split(/[-_]/)[0] === lang;

  // A caption answer's address -> {video, lang, asr, tlang}, or null when it isn't YouTube's /api/timedtext
  function trackOf(url) {
    let u;
    try { u = new URL(String(url)); } catch (e) { return null; }
    if (u.origin !== 'https://www.youtube.com' || !/^\/api\/timedtext\/?$/.test(u.pathname)) return null;
    const video = u.searchParams.get('v');
    const lang = u.searchParams.get('lang');
    if (!video || !ID.test(video) || !lang) return null;
    return { video, lang, asr: u.searchParams.get('kind') === 'asr', tlang: u.searchParams.get('tlang') || null };
  }

  // The tracks heard for a video -> the best in `lang`: a manual one before `asr`, then the one with the most lines
  function best(list, lang) {
    const ok = (list || []).filter((t) => t && !t.tlang && langIs(t.lang, lang) && Array.isArray(t.cues) && t.cues.length);
    ok.sort((a, b) => (a.asr - b.asr) || (b.cues.length - a.cues.length));
    return ok.length ? { lang: ok[0].lang, asr: !!ok[0].asr, cues: ok[0].cues } : null;
  }

  // The player's caption tracks [{languageCode, kind}] -> the one to ask for in `lang` (manual before `asr`), or null
  function pick(tracks, lang) {
    const list = (Array.isArray(tracks) ? tracks : []).filter((t) => t && langIs(t.languageCode, lang));
    return list.find((t) => t.kind !== 'asr') || list[0] || null;
  }

  // rung 2's one ask a day for `video`: true when this is it (written before the ask), false when it went today
  async function claim(env, video) {
    const now = env.now();
    const all = Object.assign({}, (await env.get('ytScore')) || {});
    for (const v of Object.keys(all)) if (!(now - all[v] < DAY)) delete all[v];
    if (all[video]) return false;
    all[video] = now;
    const keys = Object.keys(all).sort((a, b) => all[a] - all[b]).slice(-KEPT);
    await env.set('ytScore', Object.fromEntries(keys.map((k) => [k, all[k]])));
    return true;
  }
  async function unclaim(env, video) { // the player never asked (no API, not ready): the day's ask is not spent
    const all = Object.assign({}, (await env.get('ytScore')) || {});
    if (!(video in all)) return;
    delete all[video];
    await env.set('ytScore', all);
  }

  // -> {rung: 1 | 2, source: 'page' | 'player', cues, asr, log} · {rung: 3, log} (Surasura's downloader may fetch it) ·
  //    {none: 'no-page' | 'live' | 'no-captions' | 'captions' | 'closed', log} ('captions': nothing from the page or the
  //    player, and no download for it — its audio isn't Japanese by its page). `log`: what each rung did (the run log).
  async function ladder(env, video, lang) {
    const log = [];
    const page = await env.page();
    if (!page || page.video !== video) return { none: 'no-page', log };
    if (page.live) return { none: 'live', log };
    if (!(page.tracks || []).some((t) => t && langIs(t.lang, lang))) return { none: 'no-captions', log };
    const h1 = await env.heard(lang);
    if (h1) { log.push('page: heard'); return { rung: 1, source: 'page', cues: h1.cues, asr: h1.asr, log }; }
    log.push('page: nothing heard');
    if (!env.open()) return { none: 'closed', log };
    if (await claim(env, video)) {
      let r;
      try { r = (await env.ask(lang)) || { asked: false, why: 'no answer' }; } catch (e) { r = { asked: false, why: String((e && e.message) || e) }; }
      log.push('player: ' + (r.asked ? (r.heard ? 'heard' : 'nothing heard') + (r.restored ? ', put back' : ', NOT put back') : 'not asked (' + (r.why || '?') + ')'));
      if (!r.asked) await unclaim(env, video);
      if (!r.asked && r.why === 'ad') { log.push('download: not during an ad'); return { none: 'captions', log }; } // (open Ukai again after it)
      const h2 = (r.heard && r.heard.cues && r.heard.cues.length ? r.heard : null) || (await env.heard(lang));
      if (h2) return { rung: 2, source: 'player', cues: h2.cues, asr: !!h2.asr, log };
    } else log.push('player: asked already today');
    if (lang === 'ja' && page.audio === 'ja') { log.push('download'); return { rung: 3, log }; }
    return { none: 'captions', log };
  }

  // UKAI-CAPTIONS (CONTRACT.md v11): the page's own captions for `video`, sent beside its link on his Send and on Add
  // YouTube videos I open, so Surasura writes its transcript with no download. Rung 1 (what the hook heard: his Send
  // reads the score's rung 2 here, no second ask); with `opts.ask` (the automatic add), rung 2 once a video a day, the
  // same claim as the score's. Never a translation or another video's (the hook keys them), never a track whose text
  // isn't in `lang` (`script`, the content script's guessLanguage), never a machine track while a manual one went
  // unheard (the downloader would take the manual: so does the download then), and the page read again at the end (the
  // video changed meanwhile: none). Its facts (title, channel, date, length) are the player's own.
  // -> {captions: <the v11 body>, log} | {none: 'no-page'|'live'|'no-captions'|'not-heard'|'not-<lang>'|'page-changed', log}
  const MAX_TEXT = 300;
  const clip = (v) => (typeof v === 'string' ? Array.from(v).slice(0, MAX_TEXT).join('') : ''); // (whole characters: never half an emoji)
  async function forSend(env, video, lang, opts) {
    const o = opts || {};
    const log = [];
    const page = await env.page();
    if (!page || page.video !== video) return { none: 'no-page', log };
    if (page.live) return { none: 'live', log };
    const mine = (page.tracks || []).filter((t) => t && langIs(t.lang, lang));
    if (!mine.length) return { none: 'no-captions', log };
    const manual = mine.some((t) => !t.asr);
    const good = (h) => (h && Array.isArray(h.cues) && h.cues.length && !(h.asr && manual) ? h : null);
    let h = good(await env.heard(lang));
    let source = 'page';
    if (h) log.push('page: heard');
    else if (o.ask) {
      if (await claim(env, video)) {
        let r;
        try { r = (await env.ask(lang)) || { asked: false, why: 'no answer' }; } catch (e) { r = { asked: false, why: String((e && e.message) || e) }; }
        log.push('player: ' + (r.asked ? (r.heard ? 'heard' : 'nothing heard') + (r.restored ? ', put back' : ', NOT put back') : 'not asked (' + (r.why || '?') + ')'));
        if (!r.asked) await unclaim(env, video);
        h = good(r.heard) || good(await env.heard(lang));
        source = 'player';
      } else log.push('player: asked already today');
    } else log.push('page: nothing heard');
    if (!h) return { none: 'not-heard', log };
    if (h.script !== lang) { log.push('script: ' + (h.script || 'unknown')); return { none: 'not-' + lang, log }; }
    const after = await env.page();
    if (!after || after.video !== video) return { none: 'page-changed', log };
    const seconds = Number(page.seconds);
    return {
      captions: {
        schema: 1, video, language: lang, asr: !!h.asr, source, title: clip(page.title), channel: clip(page.channel),
        published: typeof page.published === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(page.published) ? page.published : null,
        seconds: Number.isFinite(seconds) && seconds > 0 && seconds <= DAY / 1000 ? seconds : null,
        cues: h.cues,
      },
      log,
    };
  }

  const api = { DAY, KEPT, MAX_TEXT, langIs, trackOf, best, pick, claim, ladder, forSend };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.UkaiYtCaptions = Object.freeze(api);
})(typeof self !== 'undefined' ? self : globalThis);
