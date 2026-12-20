// The finish (CONTRACT.md v13, POST /v1/study/<site>/<id>/finished; UKAI-WATCH-FIRST): Ukai sees him reach the end of
// a YouTube video and tells Surasura once. Finished = the furthest point the video's own clock reached while it counted
// (playing, not an ad, heard: src/watch_log.js `counting`) is at least REACH of its length, and at least COVERED of it
// was really played — a seek to the end moves neither, 2× covers as 1×, ads never count (Surasura checks the same rule
// again: its FINISH_REACH / FINISH_COVERED). A video he studied with ▶ Study this now: Surasura marks it ✓ Done with its
// cards first; one Ukai follows but he never studied (Add YouTube videos I open's): Surasura sends it to 🏁 Finished
// (Sonic's one rule). Measured from the video's own events only (no timer: its end is heard at 'ended', at any event
// past its end's mark, or when he leaves it). Pure logic: the content script's `meter`, the background's record over an `env`
// (fakeable in tests; src/background.js supplies the real one).
//
// env = {
//   now() -> ms,
//   get(key), set(key, value)     // local storage: 'ytFinish' {video: {at, site, title, language, studied, length,
//                                 //   sittings: {key: {from, to, reach, covered}}, finished, measure: {reach, covered,
//                                 //   length} (as it finished: what is sent), taken, triedAt, tries}}
//   followed(video) -> bool       // Ukai follows it (Add YouTube videos I open: added, or in his Removed)
//   token() -> string|null
//   contract() -> number|null     // Surasura's hello's contract (null: not answering)
//   post(token, site, video, body) -> {status: 'ok', done|off|none} | {status: 'busy'|'offline'|'badtoken'|'rejected'}
//   locked(fn) -> fn's result, run while nothing else changes 'ytFinish'
//   log(ev, data)                 // Ukai's run log
// }
(function (root) {
  const MIN = 60 * 1000;
  const REACH = 0.9; // of the length: the furthest point really played
  const COVERED = 0.6; // of the length: the seconds of it really played
  const CONTRACT = 13; // a Surasura before it never hears a finish
  const KEEP_MS = 7 * 24 * 60 * MIN; // a study's record (and a finish Surasura never took) is kept a week
  const KEPT = 200; // records at most (the oldest go first)
  const SITTINGS = 50; // sittings kept a video (the oldest go first)
  const RETRY_MS = MIN; // a finish Surasura didn't take: sent again after this, doubled each time ...
  const RETRY_MAX = 60 * MIN; // ... up to an hour
  const MAX_LENGTH = 24 * 3600;
  const SITES = { youtube: /^[\w-]{11}$/ };
  const LANGUAGES = ['ja', 'zh']; // a study's library (the score line's); none: Japanese (Add YouTube videos I open's)

  // The content script's measure of one sitting, from the video's own events (`mark(now, on, v)` at each, as the watch
  // log's meter): each span that counted adds how far the video's clock moved in it — bounded by the wall time × the
  // rate + 1 s; a clock that jumped (a seek inside the span, a new source) counts the span's own time at its rate — to
  // `covered`, and `reach` is the furthest point so reached (a seek moves the clock, never `reach`).
  function meter() {
    let since = null, at = 0, src = null, rate = 1, reach = 0, covered = 0;
    const mark = (now, on, v) => {
      if (since !== null) {
        const wall = Math.max(0, now - since) / 1000;
        const cap = wall * rate + 1;
        const moved = v && v.currentSrc === src && typeof v.currentTime === 'number' ? v.currentTime - at : null;
        const adv = moved !== null && moved >= 0 && moved <= cap ? moved : wall * rate;
        covered += adv;
        reach = Math.max(reach, at + adv);
      }
      since = on ? now : null;
      at = v && typeof v.currentTime === 'number' && Number.isFinite(v.currentTime) ? v.currentTime : 0;
      src = v ? v.currentSrc : null;
      rate = v && v.playbackRate > 0 ? v.playbackRate : 1;
    };
    return {
      mark,
      read: () => ({ reach: Math.round(reach * 10) / 10, covered: Math.round(covered * 10) / 10 }),
    };
  }

  const okVideo = (site, video) => Object.prototype.hasOwnProperty.call(SITES, site) && typeof video === 'string' &&
    SITES[site].test(video);
  const okNum = (n, hi) => typeof n === 'number' && Number.isFinite(n) && n >= 0 && n <= hi;

  // A video's sittings -> {reach, covered}: reach the highest; covered added across sittings, but sittings that overlap
  // in time (two tabs at once) count once — the highest of them, never a sum.
  function combined(rec) {
    const list = Object.values(rec.sittings || {}).sort((a, b) => a.from - b.from);
    let reach = 0, covered = 0, group = null;
    for (const s of list) {
      reach = Math.max(reach, s.reach);
      if (group && s.from < group.to) { group.covered = Math.max(group.covered, s.covered); group.to = Math.max(group.to, s.to); continue; }
      if (group) covered += group.covered;
      group = { to: s.to, covered: s.covered };
    }
    if (group) covered += group.covered;
    return { reach, covered };
  }

  function isFinished(rec) {
    const L = rec.length;
    if (!(L > 0)) return false;
    const c = combined(rec);
    return c.reach >= REACH * L && c.covered >= COVERED * L;
  }

  // the records, at most KEPT (a finish still to send kept before any other; then the newest); those a week old
  // dropped (said in the run log)
  const pending = (r) => (r.finished && !r.taken ? 1 : 0);
  function trim(env, all, now) {
    const out = {};
    const keys = Object.keys(all || {}).filter((v) => {
      const r = all[v];
      const old = r && now - (r.finished || r.at) > KEEP_MS;
      if (old && r.finished && !r.taken) env.log('yt-finish-forgotten', { video: v });
      return r && !old;
    }).sort((a, b) => (pending(all[a]) - pending(all[b])) || (all[a].at - all[b].at)).slice(-KEPT);
    for (const k of keys) out[k] = all[k];
    return out;
  }

  // ▶ Study this now opened Surasura's page on `video` (the popup's press, its answer `opened`): its record starts
  // afresh (a new press after Surasura took the last finish makes it count again; sittings so far kept).
  async function studied(env, site, video, title, language) {
    if (!okVideo(site, video)) return false;
    return env.locked(async () => {
      const now = env.now();
      const all = (await env.get('ytFinish')) || {};
      const was = all[video];
      const lang = LANGUAGES.includes(language) ? language : (was && was.language) || null;
      if (was && pending(was)) all[video] = Object.assign({}, was, { studied: true, language: lang }); // (its finish still goes)
      else all[video] = { at: now, site, title: typeof title === 'string' ? title.slice(0, 300) : '', language: lang, studied: true,
        length: was ? was.length : null, sittings: was && !was.taken ? was.sittings : {}, finished: null, taken: null };
      await env.set('ytFinish', trim(env, all, now));
      return true;
    });
  }

  // A sitting's measure from its page (`tab`, the sitting's `start`): {reach, covered, length}. Kept for a video he
  // studied, or one Ukai follows (`env.followed`); -> 'finished' the moment the record first meets the rule (sent at
  // once by the caller), 'kept', or false (not a video Ukai keeps a record of; a bad message).
  async function progress(env, site, video, tab, start, m) {
    if (!okVideo(site, video) || !m || !okNum(m.reach, MAX_LENGTH * 2) || !okNum(m.covered, MAX_LENGTH * 2) ||
      !Number.isFinite(start)) return false;
    const follow = await env.followed(video);
    return env.locked(async () => {
      const now = env.now();
      const all = (await env.get('ytFinish')) || {};
      let rec = all[video];
      if (!rec || rec.taken) {
        if (rec && rec.taken) return 'kept'; // spent: a rewatch after a finish is nothing (a new ▶ press counts again)
        if (!follow) return false;
        rec = { at: now, site, title: '', studied: false, length: null, sittings: {}, finished: null, taken: null };
      }
      if (okNum(m.length, MAX_LENGTH) && m.length >= 1) rec.length = m.length;
      const key = String(tab) + ':' + Math.round(start);
      const s = rec.sittings[key] || { from: start, to: start, reach: 0, covered: 0 };
      rec.sittings[key] = { from: s.from, to: Math.max(s.to, now), reach: Math.max(s.reach, m.reach), covered: Math.max(s.covered, m.covered) };
      const keys = Object.keys(rec.sittings);
      if (keys.length > SITTINGS) for (const k of keys.sort((a, b) => rec.sittings[a].from - rec.sittings[b].from).slice(0, keys.length - SITTINGS)) delete rec.sittings[k];
      const first = !rec.finished && isFinished(rec);
      if (first) { const c = combined(rec); rec.finished = now; rec.measure = { reach: c.reach, covered: c.covered, length: rec.length }; }
      all[video] = rec;
      await env.set('ytFinish', trim(env, all, now));
      return first ? 'finished' : 'kept';
    });
  }

  // Each finish not taken yet whose wait is over: sent (one at a time). Taken (done, off, none) or refused as a body
  // Surasura can't take: kept as taken (the popup's line), never sent again. Not answering, busy, another library open,
  // the pairing lost: tried again after a growing wait, a week at most. A Surasura before contract 13: never sent.
  // -> {sent: [video], kept: [video]}
  const sending = new Set();
  async function send(env) {
    const due = await env.locked(async () => {
      const now = env.now();
      const all = (await env.get('ytFinish')) || {};
      const kept = trim(env, all, now);
      if (Object.keys(kept).length !== Object.keys(all).length) await env.set('ytFinish', kept);
      return Object.keys(kept).filter((v) => {
        const r = kept[v];
        const wait = Math.min(RETRY_MAX, RETRY_MS * Math.pow(2, Math.max(0, (r.tries || 0) - 1)));
        return r.finished && !r.taken && !sending.has(v) && !(r.triedAt && now - r.triedAt < wait);
      });
    });
    const out = { sent: [], kept: [] };
    if (!due.length) return out;
    for (const v of due) sending.add(v);
    try {
      const token = await env.token();
      const contract = token ? await env.contract() : null;
      for (const v of due) {
        const r = await env.locked(async () => ((await env.get('ytFinish')) || {})[v]);
        if (!r || r.taken || !r.finished) continue;
        if (contract !== null && contract < CONTRACT) { out.kept.push(v); continue; } // (an older Surasura: never sent)
        const c = r.measure || Object.assign(combined(r), { length: r.length }); // (as it finished: later sittings never move it)
        const body = { schema: 1, reach: Math.round(c.reach / c.length * 1000) / 1000, covered: c.covered, length: c.length,
          at: r.finished, studied: !!r.studied, language: r.language || 'ja' };
        const got = !token ? { status: 'badtoken' } : contract === null ? { status: 'offline' }
          : await env.post(token, r.site, v, body);
        const taken = got.status === 'ok' ? (got.done ? 'done' : got.off ? 'off' : 'none')
          : got.status === 'rejected' ? 'rejected' : null;
        await env.locked(async () => {
          const all = (await env.get('ytFinish')) || {};
          if (!all[v] || all[v].finished !== r.finished) return; // (another finish meanwhile: its own send answers it)
          all[v] = taken ? Object.assign({}, all[v], { taken, takenAt: env.now() })
            : Object.assign({}, all[v], { triedAt: env.now(), tries: (all[v].tries || 0) + 1 });
          await env.set('ytFinish', all);
        });
        env.log('yt-finish', { video: v, studied: !!r.studied, status: got.status, taken: taken || undefined });
        (taken ? out.sent : out.kept).push(v);
      }
    } finally {
      for (const v of due) sending.delete(v);
    }
    return out;
  }

  // The popup's line for `video`: null (no study, or not studied) | 'studied' | 'waiting' (finished, Surasura not
  // taken it yet) | 'done' (taken) | 'off'.
  async function stateOf(env, video) {
    const r = ((await env.get('ytFinish')) || {})[video];
    if (!r || !r.studied || env.now() - (r.finished || r.at) > KEEP_MS) return null;
    if (!r.finished) return 'studied';
    if (!r.taken) return 'waiting';
    return r.taken === 'done' ? 'done' : r.taken === 'off' ? 'off' : null;
  }

  // Whether `video` was studied (the watch report's `studied`: the short watch keeps it)
  async function wasStudied(env, video) {
    const r = ((await env.get('ytFinish')) || {})[video];
    return !!(r && r.studied);
  }

  const api = { meter, combined, isFinished, studied, progress, send, stateOf, wasStudied, REACH, COVERED, CONTRACT, KEEP_MS,
    KEPT, RETRY_MS, RETRY_MAX };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.UkaiYtFinish = Object.freeze(api);
})(typeof self !== 'undefined' ? self : globalThis);
