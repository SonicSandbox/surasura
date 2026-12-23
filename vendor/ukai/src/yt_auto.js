// Add YouTube videos I open (an option, off by default; CONTRACT.md v5): a YouTube video he opens whose audio YouTube's
// own page data says is Japanese goes to Surasura as `POST /v1/youtube` with `"auto": true` (Surasura's transcript
// downloader, behind its own switch and risk tick). When he leaves it, Ukai reports once how long he watched it
// (`POST /v1/youtube/watched`): Surasura takes a short watch out again (its 2-minute rule), and "ended" is its
// watched-to-the-end. A video in his Removed is followed too (never added): a real watch of it brings it back
// (Surasura's Put back). Pure logic: the page's summary and the audio rule (both worlds of the content script), the
// background's decisions over an `env` (fakeable in tests; src/background.js supplies the real one). The seconds come
// from the content script's meter (src/watch_log.js: the video's own events, no timer).
//
// env = {
//   now() -> ms,
//   get(key), set(key, value)     // local storage: 'ytAuto' {video: {at, seconds, ended, state, seenAt, left, tab, triedAt}},
//                                 // 'ytSkip' {video: until}
//   on() -> bool                  // the option as it holds (Ukai's box, or Surasura's say: hello's youtube_add)
//   token() -> string|null
//   library(video) -> {contract, language, in} | null   // Surasura's hello (its contract) and the episode line's
//                                 // figures for the video (the open library's language; already in it). null: not answering
//   add(token, url, {contract, tab, video}) -> {status: 'ok', queued, removed} (v11: with the page's captions) | {status: 'refused'|'busy'|'offline'|'badtoken'|'rejected'}
//   report(token, body) -> {status: 'ok', put_back?}|{status: 'busy'|'offline'|'badtoken'|'rejected'}
//   showing() -> Set of the video ids a YouTube tab shows now
//   locked(fn) -> fn's result, run while nothing else changes 'ytAuto' / 'ytSkip'
// }
(function (root) {
  const MIN = 60 * 1000;
  const MAX_DELTA = 6 * 3600; // seconds: one hand-over counts at most this much (the page tells a session's seconds at once)
  const SKIP_MS = 24 * 60 * MIN; // a video Surasura said no to (refused, in already) is not asked again for a day
  const KEEP_MS = 24 * 60 * MIN; // a report Surasura never took is given up a day after he last watched
  const RETRY_MS = 50 * 1000; // a report Surasura was busy for (or not running) is sent again after this long
  const ADDING_MS = 10 * MIN; // an add that never answered (the worker stopped mid-ask) is forgotten after this long
  const KEPT = 200; // videos followed at most (the oldest go first)
  const ID = /^[\w-]{11}$/;
  const AUDIO_JA = /^ja([.-]|$)/i;

  // The player response -> the few facts the audio rule reads, or null when it isn't `video`'s (YouTube's page swaps
  // videos without a new page: a response may still be the last one's). {video, live, asr: [lang], audio: [{id, def}]}
  function summary(pr, video) {
    const d = pr && pr.videoDetails;
    if (!d || d.videoId !== video) return null;
    const tracks = (((pr.captions || {}).playerCaptionsTracklistRenderer || {}).captionTracks) || [];
    const formats = ((pr.streamingData || {}).adaptiveFormats) || [];
    const audio = [];
    for (const f of Array.isArray(formats) ? formats : []) {
      const a = f && f.audioTrack;
      if (a && typeof a.id === 'string' && !audio.some((x) => x.id === a.id)) audio.push({ id: a.id, def: !!a.audioIsDefault });
    }
    const length = Number(d.lengthSeconds);
    return {
      video,
      live: d.isLive === true,
      length: Number.isFinite(length) && length > 0 ? length : null, // (UKAI-WATCH-FIRST: the finish's length, never an ad's)
      asr: (Array.isArray(tracks) ? tracks : []).filter((t) => t && t.kind === 'asr' && typeof t.languageCode === 'string').map((t) => t.languageCode),
      audio,
    };
  }

  // Y1: 'ja' when the default audio track is Japanese — the track list decides first (UKAI-PHONE-PROBE: an English
  // video with a Japanese auto-dub carries `a.ja` auto-captions of the dub); only a video with no audio-track list is
  // judged by YouTube's speech recognition (its auto-caption track). Japanese subtitles alone never count. 'other'
  // when YouTube names another language; null with no signal at all, or a stream live now (no transcript yet).
  function audioOf(s) {
    if (!s || s.live) return null;
    if (s.audio.length) {
      const def = s.audio.find((a) => a.def);
      return def && AUDIO_JA.test(def.id) ? 'ja' : 'other';
    }
    if (s.asr.some((l) => AUDIO_JA.test(l))) return 'ja';
    return s.asr.length ? 'other' : null;
  }

  const okVideo = (v) => typeof v === 'string' && ID.test(v);
  const watchUrl = (v) => 'https://www.youtube.com/watch?v=' + v;

  // the followed videos, newest last, at most KEPT; adds that never answered dropped
  function trim(all, now) {
    const out = {};
    const keys = Object.keys(all || {}).filter((v) => {
      const e = all[v];
      return e && !(e.state === 'adding' && now - e.at > ADDING_MS);
    }).sort((a, b) => all[a].at - all[b].at).slice(-KEPT);
    for (const k of keys) out[k] = all[k];
    return out;
  }

  // A YouTube tab (`tabId`) opened `video` (its audio as audioOf says). -> what it did: 'off' | 'not-ja' | 'followed' |
  // 'skipped' | 'unpaired' | 'old' (a Surasura before contract 5) | 'not-ja-library' | 'in' | 'added' | 'removed' (in his
  // Removed: nothing added, followed so that a real watch brings it back) | 'refused' | 'later' (Surasura not answering
  // or busy: the next open asks again) | 'failed'
  async function opened(env, video, audio, tabId) {
    if (!okVideo(video)) return 'failed';
    if (!(await env.on())) return 'off';
    if (audio !== 'ja') return 'not-ja';
    const token = await env.token();
    if (!token) return 'unpaired';
    const first = await env.locked(async () => {
      const now = env.now();
      const all = (await env.get('ytAuto')) || {};
      if (all[video]) return 'followed'; // added already, or being added: one ask per video
      const skip = (await env.get('ytSkip')) || {};
      if (skip[video] && now < skip[video]) return 'skipped';
      return 'ask';
    });
    if (first !== 'ask') return first;
    const lib = await env.library(video);
    if (!lib) return 'later';
    if (!(lib.contract >= 5)) return 'old'; // it would take the link as his own Send, and never hear the watch
    if (lib.language !== 'ja') return 'not-ja-library'; // never a Japanese video into another language's library
    if (lib.in) return 'in';
    // followed from now on (the seconds he plays meanwhile count), unless another open took it meanwhile
    const claimed = await env.locked(async () => {
      const all = (await env.get('ytAuto')) || {};
      if (all[video]) return false;
      all[video] = Object.assign({ at: env.now(), seconds: 0, ended: false, state: 'adding' }, typeof tabId === 'number' ? { tab: tabId } : {});
      await env.set('ytAuto', trim(all, env.now()));
      return true;
    });
    if (!claimed) return 'followed';
    const r = await env.add(token, watchUrl(video), { contract: lib.contract, tab: tabId, video }); // (v11: its page captions)
    return env.locked(async () => {
      const all = (await env.get('ytAuto')) || {};
      const added = r.status === 'ok' && r.queued > 0;
      const removed = r.status === 'ok' && !added && r.removed === true;
      if ((added || removed) && all[video]) all[video] = Object.assign({}, all[video], { state: added ? 'added' : 'removed' });
      else delete all[video];
      await env.set('ytAuto', trim(all, env.now()));
      // Surasura said no to this video (in already; the downloader off, its tick not given, the link already running):
      // not asked again for a day. In his Removed: followed, never skipped (each open is followed: a real watch brings
      // it back). Not answering / busy, or YouTube's wait (an older Surasura's 409 kind 'held'; since v12 it keeps the
      // link itself): nothing kept, the next open asks again (W7).
      const held = r.status === 'refused' && r.kind === 'held';
      if ((r.status === 'ok' && !added && !removed) || (r.status === 'refused' && !held) || r.status === 'rejected') {
        const skip = (await env.get('ytSkip')) || {};
        const now = env.now();
        for (const k of Object.keys(skip)) if (skip[k] <= now) delete skip[k];
        skip[video] = now + SKIP_MS;
        await env.set('ytSkip', skip);
      }
      if (added) return 'added';
      if (removed) return 'removed';
      if (r.status === 'ok') return 'in';
      if (r.status === 'refused' && !held) return 'refused';
      if (held || r.status === 'busy' || r.status === 'offline' || r.status === 'badtoken') return 'later';
      return 'failed';
    });
  }

  // The content script's seconds for `video` (and whether it played to its end): counted only for a video Ukai follows
  // (added, or in his Removed). A word from its page takes back a leave (`left`: he came back to it); `tabId` its tab.
  async function played(env, video, seconds, ended, tabId) {
    if (!okVideo(video) || typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds < 0) return false;
    return env.locked(async () => {
      const all = (await env.get('ytAuto')) || {};
      const e = all[video];
      if (!e) return false;
      all[video] = Object.assign({}, e, {
        seconds: Math.round((e.seconds + Math.min(seconds, MAX_DELTA)) * 10) / 10,
        ended: e.ended || ended === true,
        seenAt: env.now(),
        left: false,
      }, typeof tabId === 'number' ? { tab: tabId } : {});
      await env.set('ytAuto', all);
      return true;
    });
  }

  // A tab closed, or gone to another site: the videos it showed are left (their page's own word may not have come).
  async function tabGone(env, tabId) {
    return env.locked(async () => {
      const all = (await env.get('ytAuto')) || {};
      const gone = Object.keys(all).filter((v) => all[v].tab === tabId && !all[v].left);
      if (!gone.length) return false;
      for (const v of gone) all[v] = Object.assign({}, all[v], { left: true });
      await env.set('ytAuto', all);
      return true;
    });
  }

  // its page says he left it (another video, a page with no video and no miniplayer, the page closed)
  async function left(env, video) {
    if (!okVideo(video)) return false;
    return env.locked(async () => {
      const all = (await env.get('ytAuto')) || {};
      if (!all[video]) return false;
      all[video] = Object.assign({}, all[video], { left: true });
      await env.set('ytAuto', all);
      return true;
    });
  }

  // Each video Ukai follows that he left: its one report. Left = no tab's address shows it, and its page said so, or its
  // tab closed or went to another site (`left`: no word is asked of a page while he watches). Surasura took it ->
  // forgotten (opened again later, it is in Surasura, or still in its Removed: asked afresh); not answering, busy (its
  // transcript still coming) or the pairing lost -> kept, sent again after
  // RETRY_MS (never on each tab's move), a day at most; a report it can't take (an older Surasura, a bad body) ->
  // forgotten. A tab query that fails reports nothing. `sending`: the videos being reported now (one report at a time).
  // -> {sent: [video], kept: [video]}
  const sending = new Set();
  async function sweep(env) {
    const added = await env.locked(async () => {
      const now = env.now();
      const all = (await env.get('ytAuto')) || {};
      let changed = false;
      for (const v of Object.keys(all)) {
        if (now - (all[v].seenAt || all[v].at) > KEEP_MS) { delete all[v]; changed = true; }
      }
      const kept = trim(all, now);
      if (changed || Object.keys(kept).length !== Object.keys(all).length) await env.set('ytAuto', kept);
      return Object.keys(kept).filter((v) => {
        const e = kept[v];
        return (e.state === 'added' || e.state === 'removed') && !sending.has(v) && e.left &&
          !(e.triedAt && now - e.triedAt < RETRY_MS);
      }).map((v) => [v, kept[v]]);
    });
    const out = { sent: [], kept: [] };
    if (!added.length) return out; // (nothing followed: no tab is looked at)
    const showing = await env.showing();
    const due = added.filter(([v]) => !showing.has(v) && !sending.has(v));
    if (!due.length) return out;
    for (const [v] of due) sending.add(v); // (before anything is awaited: a sweep beside this one skips them)
    try {
      const token = await env.token();
      for (const [v] of due) {
        // its seconds as they stand now (a last hand-over may have landed since it was picked)
        const e = await env.locked(async () => ((await env.get('ytAuto')) || {})[v]);
        if (!e) continue;
        const r = token ? await env.report(token, { schema: 1, video: v, seconds: e.seconds, ended: !!e.ended }) : { status: 'badtoken' };
        const drop = r.status === 'ok' || r.status === 'rejected';
        await env.locked(async () => {
          const all = (await env.get('ytAuto')) || {};
          if (!all[v]) return;
          if (drop) delete all[v];
          else all[v] = Object.assign({}, all[v], { triedAt: env.now() });
          await env.set('ytAuto', all);
        });
        (drop ? out.sent : out.kept).push(v);
      }
    } finally {
      for (const [v] of due) sending.delete(v);
    }
    return out;
  }

  // Chrome started afresh: the tabs that showed the videos it follows are gone (a restored tab has a new id and its page
  // says so again), so each is left: its report goes at the next sweep instead of waiting out KEEP_MS.
  async function restarted(env) {
    return env.locked(async () => {
      const all = (await env.get('ytAuto')) || {};
      const open = Object.keys(all).filter((v) => !all[v].left);
      if (!open.length) return false;
      for (const v of open) all[v] = Object.assign({}, all[v], { left: true });
      await env.set('ytAuto', all);
      return true;
    });
  }

  // A video Surasura keeps through YouTube's wait (UKAI-STALE: its episode line's `pending` 'held') that a tab of his
  // shows now: the page's own captions go beside its link (v11), so Surasura takes them at once — no download, out of
  // its kept record — instead of waiting out the hold. Asked from each look at its line (the icon's, the popup's, an
  // open of it, src/background.js); one ask a video at a time, and after one that didn't bring it in, none again for
  // HELD_AGAIN_MS. Nothing is sent without captions (the kept link is Surasura's already). `language`: the open
  // library's (its line's).
  // heldEnv = {now(), get(key), set(key, value) (session storage: 'ytHeldTried' {video: at}), token(),
  //   tabOf(video) -> a tab of his showing it | null, captions(tab, video, language) -> forSend's captions | null,
  //   followed(video) -> bool (Ukai's automatic add of it), post(token, url, auto, captions) -> D.postYoutube's answer}
  // -> 'sent' | 'in' | 'none' (no captions on the page) | 'no-tab' | 'unpaired' | 'soon' | 'asking' | 'later' | 'failed'
  const HELD_AGAIN_MS = 60 * 1000;
  const heldAsking = new Set();
  async function heldCaptions(env, video, language) {
    if (!okVideo(video) || (language !== 'ja' && language !== 'zh')) return 'failed';
    if (heldAsking.has(video)) return 'asking';
    heldAsking.add(video);
    try {
      const tried = (await env.get('ytHeldTried')) || {};
      if (tried[video] && env.now() - tried[video] < HELD_AGAIN_MS) return 'soon';
      const token = await env.token();
      if (!token) return 'unpaired';
      const tab = await env.tabOf(video);
      if (typeof tab !== 'number') return 'no-tab';
      const caps = await env.captions(tab, video, language);
      const r = caps ? await env.post(token, watchUrl(video), await env.followed(video), caps) : null;
      const did = !r ? 'none' : r.status === 'ok' && r.from === 'captions' ? 'sent' : r.status === 'ok' && r.in === true ? 'in'
        : ['ok', 'refused', 'rejected'].includes(r.status) ? 'failed' : 'later';
      const now = env.now();
      const next = {};
      for (const [k, at] of Object.entries(tried)) if (now - at < HELD_AGAIN_MS) next[k] = at; // (the old ones forgotten)
      if (did === 'sent' || did === 'in') delete next[video]; else next[video] = now;
      await env.set('ytHeldTried', next);
      return did;
    } finally {
      heldAsking.delete(video);
    }
  }

  const api = { summary, audioOf, opened, played, left, tabGone, sweep, restarted, heldCaptions, watchUrl, MAX_DELTA, SKIP_MS, KEEP_MS,
    RETRY_MS, ADDING_MS, KEPT, HELD_AGAIN_MS };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.UkaiYtAuto = Object.freeze(api); // (on YouTube's own page too: never changed from there)
})(typeof self !== 'undefined' ? self : globalThis);
