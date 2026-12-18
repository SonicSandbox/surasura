// Watch time (CONTRACT.md v5 § POST /v1/watch-log): how long he watched each video in his library's language (Japanese:
// YouTube's audio by the Y1 rule, Netflix / Disney+ by Japanese subtitles or audio), kept in his local Surasura for a
// later immersion time. Nothing is shown yet. Built to cost nothing while he watches:
// - the content scripts measure from the video element's own events (play, pause, ended, seeking, buffering, the sound
//   turned off, its source changing) and the page's (hidden, left): no timer, no interval, nothing per frame;
// - a session is told to the background when its tab hides and once when he leaves it; the background sends what has
//   ended in one report at once (and anything a failed report left, on the minute's look Ukai already makes), with a
//   growing wait between failed tries: no wake-up of its own.
// Only while Ukai is paired; never to anything but Surasura on 127.0.0.1.
//
// `meter()`: the content script's (both kinds of page). The rest is the background's, over an `env` (fakeable in tests;
// src/background.js supplies the real one):
// env = { now() -> ms, get(key), set(key, value) ('watchLog' in local storage), token() -> string|null,
//   post(token, sessions) -> {status: 'ok'|'busy'|'offline'|'badtoken'|'rejected'}, locked(fn) }
(function (root) {
  const MIN = 60 * 1000;
  // the video's events the meter listens to (each closes the span so far and opens the next if it still plays)
  const EVENTS = ['play', 'playing', 'pause', 'ended', 'seeking', 'seeked', 'waiting', 'ratechange', 'volumechange', 'emptied'];
  const MAX_SPAN = 6 * 3600; // seconds: one span counts at most this (a clock that jumped)
  const MAX_SESSION = 24 * 3600; // seconds: a session is at most a day (Surasura's bound)
  const MIN_SECONDS = 10; // a session shorter than this (a glance) is not kept
  const LANGS = ['ja']; // the languages counted (Japanese now)
  const SITES = { youtube: /^[\w-]{11}$/, netflix: /^\d{1,20}$/, disneyplus: /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i };
  const STALE_MS = 6 * 60 * MIN; // a session not heard of this long is over (its page died unheard)
  const KEEP_MS = 7 * 24 * 60 * MIN; // an ended session Surasura never took is given up after a week
  const KEPT = 500; // ended sessions waiting at most (the oldest go first)
  const BATCH = 100; // sessions in one report at most (Surasura's bound)
  const RETRY_MS = MIN; // the first wait after a failed report; doubled each time ...
  const RETRY_MAX = 60 * MIN; // ... up to an hour

  // Whether the video counts now: playing its own picture with data to play (not paused, ended, seeking or buffering)
  // and heard (not muted, not at volume 0). `ad`: an ad shows (YouTube's player says so).
  function counting(v, ad) {
    return !!v && !v.paused && !v.ended && !v.seeking && v.readyState > 2 && !v.muted && v.volume > 0 && !ad;
  }

  // The seconds a video counted, from the moments its events came. `mark(now, on, v)` at each event: the span since the
  // last mark is counted if it was on — bounded by how far the video's own clock moved, when it moved forward in the same
  // source (a computer asleep with the video "playing" adds nothing; a seek back or a new source leaves the span as it
  // was) — and the next span starts if `on`. `take(now, on, v)`: the seconds
  // owed, handed over.
  function meter() {
    let since = null, at = 0, src = null, rate = 1, owed = 0;
    const mark = (now, on, v) => {
      if (since !== null) {
        let span = Math.max(0, now - since) / 1000;
        if (v && v.currentSrc === src && typeof v.currentTime === 'number') {
          const media = (v.currentTime - at) / rate; // (the span's own speed: a rate change closes it at the old one)
          if (media >= 0) span = Math.min(span, media + 1);
        }
        owed += Math.min(span, MAX_SPAN);
      }
      since = on ? now : null;
      at = v && typeof v.currentTime === 'number' ? v.currentTime : 0;
      src = v ? v.currentSrc : null;
      rate = v && v.playbackRate > 0 ? v.playbackRate : 1;
    };
    return {
      mark,
      take(now, on, v) {
        mark(now, on, v);
        const s = Math.round(owed * 10) / 10;
        owed = 0;
        return s;
      },
    };
  }

  const okSession = (s) => !!s && Object.prototype.hasOwnProperty.call(SITES, s.site) && typeof s.video === 'string' &&
    SITES[s.site].test(s.video) && LANGS.includes(s.language) && Number.isFinite(s.start) && s.start > 0 &&
    typeof s.seconds === 'number' && Number.isFinite(s.seconds) && s.seconds >= 0;
  const idOf = (s) => s.site + ':' + s.video + ':' + Math.round(s.start);
  const fresh = () => ({ open: {}, done: [], closed: {}, tries: 0, retryAt: 0 });
  // Whether the log may hold anything (this worker's memory): false once a look found it empty, so the minute's look
  // reads nothing while he watches nothing; a worker started afresh looks once.
  let maybe = true;

  // an open session ended (`now`): kept for the next report when long enough. `closed[id]` counts its parts: a word
  // from its page after this (the tab's last word landing after its close, a pause past STALE_MS) opens a next part
  // whose start is a millisecond later, so Surasura keeps both (its row is the site, video and start).
  function close(log, id, now) {
    const e = log.open[id];
    delete log.open[id];
    log.closed = log.closed || {};
    log.closed[id] = { n: ((log.closed[id] || {}).n || 0) + 1, at: now };
    if (e && e.seconds >= MIN_SECONDS) {
      log.done.push({ site: e.site, video: e.video, language: e.language, start: e.start, seconds: Math.round(e.seconds * 10) / 10, ended: now });
      log.done = log.done.slice(-KEPT);
    }
  }

  // ended sessions waiting: 'watchLog'.done [{site, video, language, start, seconds, ended (ms: when it ended)}]
  // A content script's word (`s` {site, video, language, start, seconds, done}; `tabId` its tab): its seconds added to
  // its session; `done` ends it. Nothing is kept while Ukai isn't paired. -> whether it was taken.
  async function played(env, s, tabId) {
    if (!okSession(s) || !(await env.token())) return false;
    return env.locked(async () => {
      const log = Object.assign(fresh(), await env.get('watchLog'));
      const id = idOf(s);
      const part = (log.closed[id] || {}).n || 0;
      const e = log.open[id] || { site: s.site, video: s.video, language: s.language, start: Math.round(s.start) + part, seconds: 0 };
      maybe = true;
      e.seconds = Math.min(MAX_SESSION, e.seconds + Math.min(s.seconds, MAX_SPAN));
      e.at = env.now();
      if (typeof tabId === 'number') e.tab = tabId;
      log.open[id] = e;
      if (s.done) close(log, id, env.now());
      await env.set('watchLog', log);
      return true;
    });
  }

  // A tab closed or gone to another site: its sessions end (their pages' last word may not have come).
  async function tabGone(env, tabId) {
    return env.locked(async () => {
      const log = await env.get('watchLog');
      if (!log || !log.open) return false;
      const ids = Object.keys(log.open).filter((id) => log.open[id].tab === tabId);
      if (!ids.length) return false;
      for (const id of ids) close(log, id, env.now());
      await env.set('watchLog', log);
      return true;
    });
  }

  // The ended sessions, to Surasura in one report (at most BATCH; the rest at the next): taken -> forgotten; a report it
  // can't take (an older Surasura's 404, a bad body) -> let go; not answering, busy or not paired -> kept, tried again
  // after RETRY_MS, doubling to RETRY_MAX (only when something calls: a leave, the minute's look). Sessions not heard of
  // for STALE_MS end here. -> {sent: n, kept: n}
  let sending = false;
  async function flush(env) {
    if (sending || !maybe) return { sent: 0, kept: 0 };
    sending = true;
    try {
      const now = env.now();
      const batch = await env.locked(async () => {
        const got = await env.get('watchLog');
        if (!got) { maybe = false; return null; }
        const log = Object.assign(fresh(), got);
        let changed = false;
        for (const id of Object.keys(log.open)) {
          if (now - (log.open[id].at || 0) > STALE_MS) { close(log, id, now); changed = true; }
        }
        const keep = log.done.filter((d) => now - (d.ended || 0) <= KEEP_MS);
        if (keep.length !== log.done.length) { log.done = keep; changed = true; }
        for (const id of Object.keys(log.closed)) {
          if (now - (log.closed[id].at || 0) > KEEP_MS && !log.open[id]) { delete log.closed[id]; changed = true; }
        }
        if (changed) await env.set('watchLog', log);
        if (!log.done.length && !Object.keys(log.open).length) maybe = false;
        if (!log.done.length || now < log.retryAt) return null;
        return log.done.slice(0, BATCH).map(({ ended, ...d }) => d); // (when it ended stays here)
      });
      if (!batch) return { sent: 0, kept: 0 };
      const token = await env.token();
      const r = token ? await env.post(token, batch) : { status: 'badtoken' };
      const drop = r.status === 'ok' || r.status === 'rejected';
      return await env.locked(async () => {
        const log = Object.assign(fresh(), await env.get('watchLog'));
        if (drop) {
          const sent = new Set(batch.map(idOf));
          log.done = log.done.filter((d) => !sent.has(idOf(d)));
          log.tries = 0;
          log.retryAt = 0;
        } else {
          log.tries = (log.tries || 0) + 1;
          log.retryAt = env.now() + Math.min(RETRY_MAX, RETRY_MS * 2 ** (log.tries - 1));
        }
        await env.set('watchLog', log);
        return drop ? { sent: batch.length, kept: log.done.length } : { sent: 0, kept: log.done.length };
      });
    } finally {
      sending = false;
    }
  }

  // Chrome started afresh: no tab from before is open under its old id, so every open session ended (a restored tab's
  // page starts its own).
  async function restarted(env) {
    return env.locked(async () => {
      const log = await env.get('watchLog');
      if (!log || !log.open || !Object.keys(log.open).length) return false;
      for (const id of Object.keys(log.open)) close(log, id, env.now());
      await env.set('watchLog', log);
      return true;
    });
  }

  const api = { EVENTS, MAX_SPAN, MAX_SESSION, MIN_SECONDS, LANGS, STALE_MS, KEEP_MS, KEPT, BATCH, RETRY_MS, RETRY_MAX,
    counting, meter, played, tabGone, flush, restarted };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.UkaiWatchLog = Object.freeze(api);
})(typeof self !== 'undefined' ? self : globalThis);
