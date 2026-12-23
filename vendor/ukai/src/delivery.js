// Talks to Surasura on 127.0.0.1, ports 27631-27635 (and nothing else), and keeps undelivered subtitles.
(function (root) {
  // Surasura's door moves to the next port when another program holds 27631.
  const PORTS = [27631, 27632, 27633, 27634, 27635];
  const at = (port) => 'http://127.0.0.1:' + port;

  // The port that answered hello, in chrome.storage.session (`port`). The offscreen document (and Node) has no
  // chrome.storage: there it is kept in memory, for the document's life.
  let memPort = null;
  const session = () => { const c = root.chrome; return c && c.storage && c.storage.session; };
  async function keptPort() {
    const s = session();
    if (!s) return memPort;
    try { return (await s.get('port')).port || null; } catch (e) { return null; }
  }
  async function keepPort(port) {
    memPort = port || null;
    const s = session();
    if (!s) return;
    try { if (port) await s.set({ port }); else await s.remove('port'); } catch (e) { /* best effort: hello searches again */ }
  }
  // a connection error on `port`: forgotten (if it is still the kept one), so the next hello searches again
  async function losePort(port) {
    if ((await keptPort()) === port) await keepPort(null);
  }

  // A port that takes the connection but never answers (another program holding it) is given up after this long.
  const HELLO_MS = 1500;
  // `fetchFn(url)` given up after `ms`: the request aborted, and a rejection either way (a fetch that ignores the signal)
  function within(fetchFn, url, ms) {
    const ctl = typeof AbortController === 'function' ? new AbortController() : null;
    let timer = null;
    const late = new Promise((_, no) => { timer = setTimeout(() => { if (ctl) ctl.abort(); no(new Error('no answer')); }, ms); });
    return Promise.race([fetchFn(url, ctl ? { cache: 'no-store', signal: ctl.signal } : { cache: 'no-store' }), late])
      .finally(() => clearTimeout(timer));
  }

  // `promise`, or a rejection Error(`why`) after `ms`: every wait on a message or a page ends, with words to show
  function bounded(promise, ms, why) {
    let timer = null;
    const late = new Promise((_, no) => { timer = setTimeout(() => no(new Error(why || 'no answer')), ms); });
    return Promise.race([Promise.resolve(promise), late]).finally(() => clearTimeout(timer));
  }

  // Surasura's say on Ukai's options (CONTRACT.md § Surasura's say: hello's optional `auto_record` for Record by itself,
  // `youtube_add` for Add YouTube videos I open; true / false, null or missing = Ukai's own box decides), each kept in
  // chrome.storage.local (`surasuraAuto`, `surasuraYoutube`) so the background and the options page read the last one
  // heard, also after a browser restart. Only where chrome.storage is (not the offscreen document, not Node).
  const SAYS = { auto_record: 'surasuraAuto', youtube_add: 'surasuraYoutube' };
  async function keepAuto(j, fetchFn, port) {
    const c = root.chrome;
    const l = c && c.storage && c.storage.local;
    if (!l) return;
    if (j.settings && typeof j.settings === 'object') return void (await syncSay(l, j.settings, fetchFn, port).catch(() => {}));
    for (const [field, key] of Object.entries(SAYS)) {
      const v = typeof j[field] === 'boolean' ? j[field] : null;
      try { if ((await l.get(key))[key] !== v) await l.set({ [key]: v }); } catch (e) { /* best effort */ }
    }
  }

  // v6, both ways (CONTRACT.md § Both ways): the three options are one value on both sides, the newer change winning.
  // field -> [its box's key, the box's last change time (ms; none = 0: never changed since v6), v5's say key, default].
  // Event-driven only: compared at each hello Ukai already makes, and one post when his change here is the newer (his
  // tick on the ⚙ page asks hello at once; offline, the next hello sends it). No timer, no request of its own.
  const SYNC = {
    badge: ['badge', 'badgeAt', null, true],
    auto_record: ['autoRecord', 'autoRecordAt', 'surasuraAuto', false],
    youtube_add: ['youtubeAdd', 'youtubeAddAt', 'surasuraYoutube', false],
  };
  const stamp = (v) => (Number.isInteger(v) && v > 0 ? v : 0);
  const boxOf = (l, field) => { const [key, , , dflt] = SYNC[field]; return typeof l[key] === 'boolean' ? l[key] : dflt; };
  let saySending = null; // one post at a time in this page: a hello meanwhile waits for it, then compares afresh
  let sayQuietUntil = 0; // after a 503 / 5xx / 404: no post again from this page for a minute (a timestamp, no timer)
  const SAY_QUIET_MS = 60 * 1000;
  // `set` written for each field whose change time is still the one `read` had: a tick meanwhile (on the ⚙ page, or a
  // hello in another of Ukai's pages) is never written over. (chrome.storage has no compare-and-set: one read before.)
  async function setIfSame(l, set, read) {
    const now = await l.get(Object.values(SYNC).map(([, atKey]) => atKey));
    for (const [key, atKey] of Object.values(SYNC)) {
      if (stamp(now[atKey]) !== stamp(read[atKey])) { delete set[key]; delete set[atKey]; }
    }
    if (Object.keys(set).length) await l.set(set);
  }
  // `theirs` {field: {value: true|false|null, at}} (hello's, or the jobs' or figures' answer) -> Ukai's boxes:
  // Surasura's newer change taken (null: no say, the box stays), Ukai's newer one sent. v5's say (`surasuraAuto` …) no
  // longer overrides a box: its value is the box's now.
  async function syncSay(l, theirs, fetchFn, port) {
    if (saySending) await saySending; // (never rejects) its answer first, then this one compares with it
    const got = await l.get(Object.values(SYNC).flatMap(([key, at, say]) => (say ? [key, at, say] : [key, at])));
    const set = {}, send = {};
    for (const [field, [key, atKey, say]] of Object.entries(SYNC)) {
      let box = boxOf(got, field);
      if (say && got[say] != null) { // v5's say, as he last saw the box: its value now
        if (typeof got[say] === 'boolean') box = got[say];
        set[say] = null;
      }
      const t = theirs[field];
      if (t && typeof t === 'object') {
        const at = stamp(t.at), mine = stamp(got[atKey]);
        if (at > mine) {
          if (typeof t.value === 'boolean') box = t.value;
          set[atKey] = at;
        } else if (mine > at) send[field] = { value: box, at: mine };
      }
      if (box !== boxOf(got, field)) set[key] = box;
    }
    await setIfSame(l, set, got);
    if (Object.keys(send).length && port && Date.now() >= sayQuietUntil && !saySending) {
      saySending = sendSay(l, send, fetchFn, port).catch(() => {}).finally(() => { saySending = null; });
      await saySending;
    }
  }
  // POST /v1/settings with Ukai's newer changes -> Surasura's answer taken for each (its newer one, or its own time
  // for ours) unless he ticked again meanwhile; unpaired or offline: nothing kept, the next hello tries again; busy or
  // an older Surasura (404): quiet a minute; a body it refused: Surasura's taken.
  async function sendSay(l, send, fetchFn, port) {
    const token = (await l.get('token')).token;
    if (!token) return;
    const read = Object.fromEntries(Object.entries(send).map(([f, v]) => [SYNC[f][1], v.at]));
    let r;
    try {
      r = await bounded(fetchFn(at(port) + '/v1/settings', { method: 'POST', headers: hdr(token, { 'Content-Type': 'application/json' }), body: JSON.stringify({ schema: 1, settings: send }) }), STATS_MS, 'late');
    } catch (e) { return; }
    if (r.status === 401) return void (await forgetToken(token));
    let j = null;
    try { j = await bounded(r.json(), STATS_MS, 'late'); } catch (e) { /* ignore */ }
    if (r.status === 200 && j && j.settings && typeof j.settings === 'object') {
      const set = {};
      for (const field of Object.keys(send)) {
        const t = j.settings[field];
        if (!t || typeof t !== 'object') continue;
        const [key, atKey] = SYNC[field];
        if (typeof t.value === 'boolean') set[key] = t.value;
        set[atKey] = stamp(t.at);
      }
      await setIfSame(l, set, read);
    } else if (r.status === 400) { // never sent again on each hello: Surasura's own value stands
      globalThis.UKAI_DEBUG && console.log('[surasura] settings refused:', j && j.why);
      await setIfSame(l, Object.fromEntries(Object.keys(send).map((f) => [SYNC[f][1], 0])), read);
    } else sayQuietUntil = Date.now() + SAY_QUIET_MS;
  }
  // Surasura's options heard on an answer Ukai asked anyway (GET /v1/jobs, GET /v1/stats: v6): as at a hello
  async function heardSay(j, fetchFn, port) {
    const c = root.chrome;
    const l = c && c.storage && c.storage.local;
    if (!l || !j || !j.settings || typeof j.settings !== 'object') return;
    await syncSay(l, j.settings, fetchFn, port).catch(() => {});
  }

  // Tries the kept port first, then 27631, 27632, ... 27635 in order, each for at most `ms`; the first 200 whose body
  // says `app: "surasura"` is kept.
  async function hello(fetchFn, ms = HELLO_MS) {
    const kept = await keptPort();
    const order = PORTS.includes(kept) ? [kept].concat(PORTS.filter((p) => p !== kept)) : PORTS;
    for (const port of order) {
      try {
        const r = await within(fetchFn, at(port) + '/v1/hello', ms);
        if (!r.ok) continue;
        const j = await within(() => r.json(), '', ms);
        if (j && j.app === 'surasura') { await keepPort(port); await keepAuto(j, fetchFn, port); await keepBuild(j); return j; }
      } catch (e) { /* refused, no answer in time, or not JSON: the next port */ }
    }
    await keepPort(null);
    return null;
  }

  // hello's `ukai_build` (UKAI-STALE): the Ukai build Surasura put in its folder, kept as 'surasuraBuild' for
  // src/build.js (a stale worker reloads itself once); written only when it changes; a Surasura that doesn't say: none
  async function keepBuild(j) {
    const c = root.chrome;
    const l = c && c.storage && c.storage.local;
    if (!l) return;
    const v = typeof j.ukai_build === 'string' && j.ukai_build.length <= 23 ? j.ukai_build : null;
    try {
      const was = (await l.get('surasuraBuild')).surasuraBuild;
      if ((was === undefined ? null : was) !== v) await (v === null ? l.remove('surasuraBuild') : l.set({ surasuraBuild: v }));
    } catch (e) { /* best effort: the next hello tries again */ }
  }

  // -> {url, port}: the kept port, or the one hello finds; null when none answers. Nothing but hello is ever sent to a
  // port that has not said it is Surasura (the token must not reach another program holding 27631).
  async function door(fetchFn) {
    let port = await keptPort();
    if (!port && (await hello(fetchFn))) port = await keptPort();
    return port ? { url: at(port), port } : null;
  }

  // A 401: Surasura no longer knows this token, so it is forgotten (the popup then shows Connect). Only if it is still
  // the stored one: a request sent before a new pairing must not remove the new token. `lostToken` is written first,
  // so the popup's redraw on the removal already says why. The offscreen document has no chrome.storage: it asks the
  // background, which does the same.
  async function forgetToken(token) {
    const c = root.chrome;
    if (!token || !c) return;
    try {
      if (!(c.storage && c.storage.local)) return void (await c.runtime.sendMessage({ type: 'forgetToken', token }));
      if ((await c.storage.local.get('token')).token !== token) return;
      await c.storage.local.set({ lostToken: true });
      await c.storage.local.remove('token');
    } catch (e) { /* best effort: the next 401 tries again */ }
  }

  // Pairing (Surasura's one-Allow flow): ask, then look every second until the learner answers there (no code since
  // contract 7). -> {status: 'asked', pair} | offline | busy (another extension is being asked, or Surasura is busy) |
  //    closed (Surasura's window is not open) | unsupported (this Surasura has no pairing) | rejected
  async function pairAsk(version, fetchFn) {
    const d = await door(fetchFn);
    if (!d) return { status: 'offline' };
    let r;
    try {
      r = await fetchFn(d.url + '/v1/pair', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ version: version || '' }),
      });
    } catch (e) {
      await losePort(d.port);
      return { status: 'offline' };
    }
    let j = null;
    try { j = await r.json(); } catch (e) { /* ignore */ }
    // contract 7: no code (an older Surasura still sends one: not read)
    if (r.status === 200 && j && typeof j.pair === 'string') return { status: 'asked', pair: j.pair };
    if (r.status === 404) return { status: 'unsupported' };
    if (r.status === 503 && j && j.kind === 'closed') return { status: 'closed' };
    if (r.status === 409 || r.status >= 500) return { status: 'busy', why: j && j.why };
    return { status: 'rejected', why: (j && j.why) || 'HTTP ' + r.status };
  }

  // -> {status: 'waiting' | 'denied' | 'gone' | 'offline' | 'busy' | 'rejected'} | {status: 'allowed', token}
  // (the token comes once: the caller keeps it before anything else)
  async function pairClaim(pair, fetchFn) {
    const d = await door(fetchFn);
    if (!d) return { status: 'offline' };
    let r;
    try {
      r = await fetchFn(d.url + '/v1/pair/' + encodeURIComponent(pair), { cache: 'no-store' });
    } catch (e) {
      await losePort(d.port);
      return { status: 'offline' };
    }
    let j = null;
    try { j = await r.json(); } catch (e) { /* ignore */ }
    if (r.status === 404) return { status: 'gone' };
    if (r.status >= 500) return { status: 'busy' };
    if (r.status !== 200 || !j) return { status: 'rejected', why: (j && j.why) || 'HTTP ' + r.status };
    if (j.state === 'allowed') return typeof j.token === 'string' && j.token ? { status: 'allowed', token: j.token } : { status: 'rejected', why: 'no token' };
    if (j.state === 'denied') return { status: 'denied' };
    return { status: 'waiting' };
  }

  // -> {status: added|exists|offline|busy|badtoken|rejected, why?, item?, tier?} (`tier`: where it went, since v12)
  async function post(payload, token, fetchFn) {
    const d = await door(fetchFn);
    if (!d) return { status: 'offline' };
    let r;
    try {
      r = await fetchFn(d.url + '/v1/online-subtitle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Surasura-Token': token || '' },
        body: JSON.stringify(payload),
      });
    } catch (e) {
      await losePort(d.port);
      return { status: 'offline' };
    }
    if (r.status === 401) { await forgetToken(token); return { status: 'badtoken' }; }
    if (r.status === 503) return { status: 'busy' };
    let j = null;
    try { j = await r.json(); } catch (e) { /* ignore */ }
    if (r.status === 200 && j && j.ok) {
      return Object.assign({ status: j.added ? 'added' : 'exists', item: j.item }, typeof j.tier === 'string' ? { tier: j.tier } : {});
    }
    if (r.status >= 500) return { status: 'busy' };
    return { status: 'rejected', why: (j && j.why) || 'HTTP ' + r.status };
  }

  const keyOf = (p) => [p.site, p.video_id, p.language].join('|');
  const RETRY = new Set(['offline', 'busy', 'badtoken']);

  // The waiting list is capped in BYTES (chrome.storage.local holds 10 MB in all; cues are ~3 bytes per
  // Japanese character and a cover is base64). Counted as UTF-8 bytes of the JSON, as Chrome counts.
  const MAX_QUEUE_BYTES = 8 * 1024 * 1024;
  const byteSize = (v) => new TextEncoder().encode(JSON.stringify(v)).length;

  // Pure. Put `incoming` last (replacing the same episode) and fit the list under `cap` bytes:
  // first the artwork of waiting payloads is dropped (oldest first, the incoming one last); if it still does
  // not fit, the incoming subtitle is refused. Nothing already waiting is ever thrown away.
  // -> {queue, refused, coversDropped}
  function fitQueue(queue, incoming, cap) {
    const q = queue.filter((p) => keyOf(p) !== keyOf(incoming)).concat([incoming]);
    let coversDropped = 0;
    let total = byteSize(q);
    for (let i = 0; i < q.length && total > cap; i++) {
      if (q[i].cover) {
        const { cover, ...rest } = q[i]; // eslint-disable-line no-unused-vars
        q[i] = rest;
        coversDropped++;
        total = byteSize(q);
      }
    }
    if (total > cap) return { queue: queue.filter((p) => keyOf(p) !== keyOf(incoming)), refused: true, coversDropped: 0 };
    return { queue: q, refused: false, coversDropped };
  }

  // deps: {fetch, storage: {get(key), set(key, value)}}
  async function deliver(payload, deps, cap) {
    const token = await deps.storage.get('token');
    const res = await post(payload, token, deps.fetch);
    if (RETRY.has(res.status)) {
      const old = (await deps.storage.get('queue')) || [];
      const fit = fitQueue(old, payload, cap || MAX_QUEUE_BYTES);
      let saved = !fit.refused;
      if (saved) {
        try { await deps.storage.set('queue', fit.queue); } catch (e) { saved = false; } // quota said no
      }
      res.queued = saved;
      if (!saved) res.queueFull = true;
    }
    return res;
  }

  async function flush(deps) {
    const q = (await deps.storage.get('queue')) || [];
    if (!q.length) return { sent: 0, left: 0 };
    if (!(await hello(deps.fetch))) return { sent: 0, left: q.length };
    const token = await deps.storage.get('token');
    const left = [];
    let sent = 0, stop = false;
    for (const p of q) {
      if (stop) { left.push(p); continue; }
      const res = await post(p, token, deps.fetch);
      if (RETRY.has(res.status)) { left.push(p); stop = true; } else sent++;
    }
    await deps.storage.set('queue', left);
    return { sent, left: left.length };
  }

  // info: {title, show, season, episode} (edited in the popup); strips the URL's query/hash.
  function buildPayload(st, track, cues, info, cover) {
    const num = (v) => (v === '' || v == null || !Number.isFinite(+v) ? null : +v);
    const p = {
      schema: 1,
      site: st.site,
      video_id: st.videoId,
      url: String(st.url).split(/[?#]/)[0],
      language: track.language || 'und',
      title: (info.title || '').trim() || st.docTitle || st.videoId,
      cues,
    };
    if (info.show && info.show.trim()) {
      p.show = { title: info.show.trim() };
      if (num(info.season) != null) p.show.season = num(info.season);
      if (num(info.episode) != null) p.show.episode = num(info.episode);
    }
    if (cover) p.cover = cover;
    return p;
  }

  // ---- v2: jobs and clips ----
  const hdr = (token, extra) => Object.assign({ 'X-Surasura-Token': token || '' }, extra || {});

  // A list of jobs not in after this long is 'busy' (Surasura slow under load): the popup and the minute's look go on.
  const JOBS_MS = 15000;
  // -> {status: 'ok', jobs} | {status: 'offline'|'badtoken'|'busy'|'unsupported'}
  async function getJobs(token, fetchFn, ms = JOBS_MS) {
    const d = await door(fetchFn);
    if (!d) return { status: 'offline' };
    const ctl = typeof AbortController === 'function' ? new AbortController() : null;
    const opts = { headers: hdr(token), cache: 'no-store' };
    if (ctl) opts.signal = ctl.signal;
    let r;
    try {
      r = await bounded(fetchFn(d.url + '/v1/jobs', opts), ms, 'late');
    } catch (e) {
      if (e && e.message === 'late') { if (ctl) ctl.abort(); return { status: 'busy' }; }
      await losePort(d.port);
      return { status: 'offline' };
    }
    try {
      if (r.status === 401) { await forgetToken(token); return { status: 'badtoken' }; }
      if (r.status === 503) return { status: 'busy' };
      if (r.status === 404) return { status: 'unsupported' };
      const j = await bounded(r.json(), ms, 'late');
      await heardSay(j, fetchFn, d.port); // (v6: Surasura's options ride along)
      return { status: 'ok', jobs: (j && j.jobs) || [] };
    } catch (e) {
      if (e && e.message === 'late') { if (ctl) ctl.abort(); return { status: 'busy' }; }
      return { status: 'offline' };
    }
  }

  // The episode line's figures (CONTRACT.md v4) are asked on a tab's move: given up quickly, never a wait anyone sees.
  const STATS_MS = 5000;
  // -> {status: 'ok', stats} | {status: 'offline'|'badtoken'|'busy'|'unsupported'} (an older Surasura: no such route)
  async function getStats(token, site, id, fetchFn, ms = STATS_MS) {
    const d = await door(fetchFn);
    if (!d) return { status: 'offline' };
    const ctl = typeof AbortController === 'function' ? new AbortController() : null;
    const opts = { headers: hdr(token), cache: 'no-store' };
    if (ctl) opts.signal = ctl.signal;
    let r;
    try {
      r = await bounded(fetchFn(d.url + '/v1/stats/' + encodeURIComponent(site) + '/' + encodeURIComponent(id), opts), ms, 'late');
    } catch (e) {
      if (e && e.message === 'late') { if (ctl) ctl.abort(); return { status: 'busy' }; }
      await losePort(d.port);
      return { status: 'offline' };
    }
    try {
      if (r.status === 401) { await forgetToken(token); return { status: 'badtoken' }; }
      if (r.status === 404) return { status: 'unsupported' };
      if (r.status !== 200) return { status: 'busy' };
      const j = await bounded(r.json(), ms, 'late');
      await heardSay(j, fetchFn, d.port); // (v6: Surasura's options ride along)
      return j && j.ok && typeof j.in_library === 'boolean' ? { status: 'ok', stats: j } : { status: 'busy' };
    } catch (e) {
      if (e && e.message === 'late') { if (ctl) ctl.abort(); return { status: 'busy' }; }
      return { status: 'offline' };
    }
  }

  // Surasura answers 503 while it is busy (e.g. making cards from the clips it just got) and a connection can drop for a
  // moment: try again a few times before calling it "not answering". -> the last Response, or throws the last error.
  // about 3 1/2 minutes in all: making cards from a finished episode can keep Surasura busy for a while
  const WAITS = [2000, 5000, 10000, 15000, 20000, 30000, 30000, 30000, 30000, 30000];
  const realSleep = (ms) => new Promise((r) => setTimeout(r, ms));
  // waits `ms` in half-second steps so a Stop is noticed within half a second
  async function waitInterruptible(ms, sleep, shouldStop) {
    for (let left = ms; left > 0; left -= 500) {
      if (shouldStop && shouldStop()) throw new Error('stopped');
      await (sleep || realSleep)(Math.min(500, left));
    }
    if (shouldStop && shouldStop()) throw new Error('stopped');
  }

  // `path` on the kept port; no answer even at the end forgets the port (the next hello searches again)
  async function fetchRetry(fetchFn, path, opts, sleep, shouldStop) {
    const d = await door(fetchFn);
    if (!d) throw new Error('Surasura is not answering');
    const url = d.url + path;
    for (let i = 0; ; i++) {
      let r = null, err = null;
      try { r = await fetchFn(url, opts); } catch (e) { err = e; }
      if (r && r.status !== 503) return r;
      globalThis.UKAI_DEBUG && console.log('[surasura] ' + url.split('/v1/')[1] + ' ->', r ? r.status + ' (busy)' : 'no answer: ' + err, i < WAITS.length ? '; trying again' : '; giving up');
      if (i >= WAITS.length) { if (r) return r; await losePort(d.port); throw err; }
      await waitInterruptible(WAITS[i], sleep, shouldStop);
    }
  }

  // -> 'ok' | 'gone' (404: skip) | 'toolarge' | 'abort' (Surasura still busy / not answering after retries, wrong token)
  async function postClip(token, job, n, blob, start, end, fetchFn, sleep, shouldStop) {
    try {
      const r = await fetchRetry(fetchFn, '/v1/jobs/' + job + '/clips/' + n, {
        method: 'POST',
        headers: hdr(token, { 'Content-Type': 'video/webm', 'X-Clip-Start': String(start), 'X-Clip-End': String(end) }),
        body: blob,
      }, sleep, shouldStop);
      if (r.status === 200) return 'ok';
      if (r.status === 404) return 'gone';
      if (r.status === 413) return 'toolarge';
      if (r.status === 401) await forgetToken(token);
      globalThis.UKAI_DEBUG && console.log('[surasura] clip ' + n + ' of job ' + job + ': HTTP ' + r.status);
      return 'abort';
    } catch (e) {
      return 'abort';
    }
  }

  // `rev`: the job's lines' revision as GET /v1/jobs listed it (echoed so a `done` for an older set of lines never
  // closes lines Surasura added since; Surasura without it keeps the job open until every line has a clip or failed)
  async function postDone(token, job, failed, fetchFn, sleep, shouldStop, rev) {
    try {
      const body = Number.isInteger(rev) ? { failed, rev } : { failed };
      const r = await fetchRetry(fetchFn, '/v1/jobs/' + job + '/done', {
        method: 'POST', headers: hdr(token, { 'Content-Type': 'application/json' }), body: JSON.stringify(body),
      }, sleep, shouldStop);
      if (r.status !== 200) globalThis.UKAI_DEBUG && console.log('[surasura] done of job ' + job + ': HTTP ' + r.status);
      if (r.status === 401) await forgetToken(token);
      return r.status === 200;
    } catch (e) {
      return false;
    }
  }

  // -> {status:'ok', queued, removed?} | {status:'refused', why} (409) | badtoken | busy | offline | {status:'rejected', why}
  // `auto`: Add YouTube videos I open's add (CONTRACT.md v5: one video's watch link; `removed` true when that video is
  // in his Removed and nothing ran)
  // `captions` (CONTRACT.md v11, UKAI-CAPTIONS; src/yt_captions.js forSend): the page's own captions for the one video,
  // sent beside its link so Surasura writes the transcript with no download -> also {added, from: 'captions', asr, hear,
  // in}. A body Surasura can't take (400) goes again once as the link alone: today's route. `held` (v12): YouTube's
  // wait is on, Surasura kept the link and sends it by itself once it ends. A 409's `kind` ('held': that wait, v12).
  async function postYoutube(token, urls, fetchFn, auto, captions) {
    const d = await door(fetchFn);
    if (!d) return { status: 'offline' };
    const r = await postYoutubeOnce(d, token, urls, fetchFn, auto, captions);
    if (captions && r.status === 'rejected' && r.code === 400) return postYoutubeOnce(d, token, urls, fetchFn, auto, null);
    return r;
  }
  async function postYoutubeOnce(d, token, urls, fetchFn, auto, captions) {
    const body = Object.assign({ schema: 1, urls }, auto ? { auto: true } : {}, captions ? { captions } : {});
    let r;
    try {
      const go = fetchFn(d.url + '/v1/youtube', { method: 'POST', headers: hdr(token, { 'Content-Type': 'application/json' }), body: JSON.stringify(body) });
      r = await (auto ? bounded(go, JOBS_MS, 'late') : go); // (nobody waits on an automatic add: never held for good)
    } catch (e) {
      if (e && e.message === 'late') return { status: 'busy' };
      await losePort(d.port);
      return { status: 'offline' };
    }
    if (r.status === 401) { await forgetToken(token); return { status: 'badtoken' }; }
    if (r.status === 503) return { status: 'busy' };
    let j = null;
    try { j = await r.json(); } catch (e) { /* ignore */ }
    if (r.status === 200 && j && j.ok) {
      return Object.assign({ status: 'ok', queued: j.queued }, auto ? { removed: j.removed === true } : {},
        j.from === 'captions' ? { from: 'captions', added: j.added, asr: j.asr === true, hear: j.hear === true } : {},
        j.in === true ? { in: true } : {}, j.held === true ? { held: true } : {});
    }
    // `risk`: only the downloader's risk tick is missing (v8): the popup offers that tick in place
    if (r.status === 409) {
      return { status: 'refused', why: (j && j.why) || 'Surasura said no', risk: !!(j && j.kind === 'risk'),
        kind: j && typeof j.kind === 'string' ? j.kind : null };
    }
    return { status: 'rejected', why: (j && j.why) || 'HTTP ' + r.status, code: r.status };
  }

  // The YouTube risk tick (CONTRACT.md v8, GET / POST /v1/youtube/risk): Surasura's own setting, read and set over the
  // pairing; Ukai keeps no copy. `ticked` undefined: read it; true / false: set it.
  // -> {status: 'ok', ticked, words, tip, note, why} (the downloader's own words, `note` its line of what the OK lets
  //    through; `why`: why a send would still be refused, or
  //    null; `hold` (v12): YouTube's wait, {until, tip} — the popup's one ⏳ mark — or null) | {status: 'refused', why} (409: no downloader) | busy | offline | badtoken | unsupported (an older Surasura)
  async function youtubeRisk(token, fetchFn, ticked) {
    const d = await door(fetchFn);
    if (!d) return { status: 'offline' };
    const opts = typeof ticked === 'boolean'
      ? { method: 'POST', headers: hdr(token, { 'Content-Type': 'application/json' }), body: JSON.stringify({ schema: 1, ticked }) }
      : { headers: hdr(token), cache: 'no-store' };
    let r;
    try {
      r = await bounded(fetchFn(d.url + '/v1/youtube/risk', opts), STATS_MS, 'late');
    } catch (e) {
      if (e && e.message === 'late') return { status: 'busy' };
      await losePort(d.port);
      return { status: 'offline' };
    }
    if (r.status === 401) { await forgetToken(token); return { status: 'badtoken' }; }
    if (r.status === 404) return { status: 'unsupported' };
    let j = null;
    try { j = await bounded(r.json(), STATS_MS, 'late'); } catch (e) { /* ignore */ }
    if (r.status === 200 && j && j.ok && typeof j.ticked === 'boolean' && typeof j.words === 'string') {
      return { status: 'ok', ticked: j.ticked, words: j.words, tip: typeof j.tip === 'string' ? j.tip : '',
        note: typeof j.note === 'string' ? j.note : '', why: typeof j.why === 'string' ? j.why : null,
        hold: j.hold && typeof j.hold.tip === 'string' && j.hold.tip ? { until: j.hold.until, tip: j.hold.tip } : null };
    }
    if (r.status === 409) return { status: 'refused', why: (j && j.why) || 'Surasura said no' };
    return { status: 'busy' };
  }

  // ↩ Put back (CONTRACT.md v9, POST /v1/youtube/put-back): a YouTube video in his Removed back through Surasura's own
  // Put back (undoable there), never downloaded again. `video`: its 11-character id.
  // -> {status: 'ok'} | {status: 'refused', why} (409: in no Removed any more) | busy | offline | badtoken |
  //    unsupported (an older Surasura) | {status: 'rejected', why}
  async function putBack(token, video, fetchFn) {
    const d = await door(fetchFn);
    if (!d) return { status: 'offline' };
    let r;
    try {
      r = await bounded(fetchFn(d.url + '/v1/youtube/put-back', { method: 'POST', headers: hdr(token, { 'Content-Type': 'application/json' }), body: JSON.stringify({ schema: 1, video }) }), STATS_MS, 'late');
    } catch (e) {
      if (e && e.message === 'late') return { status: 'busy' };
      await losePort(d.port);
      return { status: 'offline' };
    }
    if (r.status === 401) { await forgetToken(token); return { status: 'badtoken' }; }
    if (r.status === 404) return { status: 'unsupported' };
    if (r.status === 503) return { status: 'busy' };
    let j = null;
    try { j = await bounded(r.json(), STATS_MS, 'late'); } catch (e) { /* ignore */ }
    if (r.status === 200 && j && j.ok && j.put_back === true) return { status: 'ok' };
    if (r.status === 409) return { status: 'refused', why: (j && j.why) || 'Surasura said no' };
    if (r.status >= 500) return { status: 'busy' };
    return { status: 'rejected', why: (j && j.why) || 'HTTP ' + r.status };
  }

  // ✓ Known from the popup's words (CONTRACT.md v12, POST /v1/words/mark and /v1/words/undo): the journey page's own
  // marks, written as Surasura's word card writes them. -> {status: 'ok', undo_id} (mark) / {status: 'ok'} (undo) |
  // {status: 'refused', why} | busy | offline | badtoken | unsupported (an older Surasura)
  async function wordsCall(token, route, body, fetchFn) {
    const d = await door(fetchFn);
    if (!d) return { status: 'offline' };
    let r;
    try {
      r = await bounded(fetchFn(d.url + route, { method: 'POST', headers: hdr(token, { 'Content-Type': 'application/json' }), body: JSON.stringify(Object.assign({ schema: 1 }, body)) }), STATS_MS, 'late');
    } catch (e) {
      if (e && e.message === 'late') return { status: 'busy' };
      await losePort(d.port);
      return { status: 'offline' };
    }
    if (r.status === 401) { await forgetToken(token); return { status: 'badtoken' }; }
    if (r.status === 404) return { status: 'unsupported' };
    if (r.status === 503) return { status: 'busy' };
    let j = null;
    try { j = await bounded(r.json(), STATS_MS, 'late'); } catch (e) { /* ignore */ }
    if (r.status === 200 && j && j.ok) return Object.assign({ status: 'ok' }, typeof j.undo_id === 'string' ? { undo_id: j.undo_id } : {});
    if (r.status >= 500) return { status: 'busy' };
    return { status: 'refused', why: (j && j.why) || 'Surasura said no' };
  }
  const markWord = (token, lang, word, fetchFn) => wordsCall(token, '/v1/words/mark', { lang, word, mark: 'known' }, fetchFn);
  const undoMark = (token, lang, undoId, fetchFn) => wordsCall(token, '/v1/words/undo', { lang, undo_id: undoId }, fetchFn);

  // The one report when he leaves a video Ukai follows (CONTRACT.md v5, POST /v1/youtube/watched):
  // `report` {schema: 1, video, seconds, ended} -> {status: 'ok', removed, put_back, why} | busy (503: its transcript still coming,
  // no library open) | offline | badtoken | {status: 'rejected', why} (a body it can't take, an older Surasura's 404)
  async function postWatched(token, report, fetchFn) {
    const d = await door(fetchFn);
    if (!d) return { status: 'offline' };
    let r;
    try {
      r = await bounded(fetchFn(d.url + '/v1/youtube/watched', { method: 'POST', headers: hdr(token, { 'Content-Type': 'application/json' }), body: JSON.stringify(report) }), STATS_MS, 'late');
    } catch (e) {
      if (e && e.message === 'late') return { status: 'busy' };
      await losePort(d.port);
      return { status: 'offline' };
    }
    if (r.status === 401) { await forgetToken(token); return { status: 'badtoken' }; }
    if (r.status === 503) return { status: 'busy' };
    let j = null;
    try { j = await r.json(); } catch (e) { /* ignore */ }
    if (r.status === 200 && j && j.ok) return { status: 'ok', removed: j.removed === true, put_back: j.put_back === true, why: j.why || null };
    if (r.status >= 500) return { status: 'busy' };
    return { status: 'rejected', why: (j && j.why) || 'HTTP ' + r.status };
  }

  // The watch-time log's report (CONTRACT.md v5, POST /v1/watch-log): `sessions` [{site, video, language, start,
  // seconds}] -> {status: 'ok', kept} | busy (503) | offline | badtoken | {status: 'rejected', why} (a bad body, an older
  // Surasura's 404: let go)
  async function postWatchLog(token, sessions, fetchFn) {
    const d = await door(fetchFn);
    if (!d) return { status: 'offline' };
    let r;
    try {
      r = await bounded(fetchFn(d.url + '/v1/watch-log', { method: 'POST', headers: hdr(token, { 'Content-Type': 'application/json' }), body: JSON.stringify({ schema: 1, sessions }) }), STATS_MS, 'late');
    } catch (e) {
      if (e && e.message === 'late') return { status: 'busy' };
      await losePort(d.port);
      return { status: 'offline' };
    }
    if (r.status === 401) { await forgetToken(token); return { status: 'badtoken' }; }
    if (r.status === 503) return { status: 'busy' };
    let j = null;
    try { j = await r.json(); } catch (e) { /* ignore */ }
    if (r.status === 200 && j && j.ok) return { status: 'ok', kept: j.kept };
    if (r.status >= 500) return { status: 'busy' };
    return { status: 'rejected', why: (j && j.why) || 'HTTP ' + r.status };
  }

  // The score before Send and ▶ Study this now (CONTRACT.md v10): POST / GET /v1/score/<site>/<id>, POST
  // /v1/study/<site>/<id>. Surasura's route waits up to 3 s for its counter (5 s for the study page), then answers
  // `pending`; past SCORE_MS with no answer at all: busy.
  const SCORE_MS = 15000;
  // -> {status: 'ok', answer} | {status: 'pending', pending} | {status: 'none', none} (no caption text, no words) |
  //    {status: 'refused', kind, why} (409: in, risk, cap, refused, none, no-plan) | {status: 'unasked'} (GET: none
  //    asked) | unsupported (404: a Surasura before v10) | busy | offline | badtoken | {status: 'rejected', why} (400)
  async function scoreCall(token, route, opts, fetchFn) {
    const d = await door(fetchFn);
    if (!d) return { status: 'offline' };
    const ctl = typeof AbortController === 'function' ? new AbortController() : null;
    if (ctl) opts.signal = ctl.signal;
    let r;
    try {
      r = await bounded(fetchFn(d.url + route, opts), SCORE_MS, 'late');
    } catch (e) {
      if (e && e.message === 'late') { if (ctl) ctl.abort(); return { status: 'busy' }; }
      await losePort(d.port);
      return { status: 'offline' };
    }
    if (r.status === 401) { await forgetToken(token); return { status: 'badtoken' }; }
    let j = null;
    try { j = await bounded(r.json(), SCORE_MS, 'late'); } catch (e) { /* ignore */ }
    if (r.status === 404) return j && j.kind === 'none' ? { status: 'unasked' } : { status: 'unsupported' };
    if (r.status === 503) return { status: 'busy', why: (j && j.why) || null };
    if (r.status === 409) return { status: 'refused', kind: j && typeof j.kind === 'string' ? j.kind : null, why: (j && j.why) || 'Surasura said no' };
    if (r.status === 200 && j && j.ok) {
      if (typeof j.pending === 'string') return { status: 'pending', pending: j.pending };
      if (typeof j.none === 'string') return { status: 'none', none: j.none };
      return { status: 'ok', answer: j };
    }
    if (r.status >= 500) return { status: 'busy' };
    return { status: 'rejected', why: (j && j.why) || 'HTTP ' + r.status };
  }
  const route = (kind, site, id) => '/v1/' + kind + '/' + encodeURIComponent(site) + '/' + encodeURIComponent(id);
  // `body` {schema: 1, language, title, source, cues, partial, asr} (the text Ukai holds or the player loaded), or
  // {schema: 1, language, title, press?} (YouTube: Surasura's downloader fetches it)
  function postScore(token, site, id, body, fetchFn) {
    return scoreCall(token, route('score', site, id), { method: 'POST', headers: hdr(token, { 'Content-Type': 'application/json' }), body: JSON.stringify(body), cache: 'no-store' }, fetchFn);
  }
  function getScore(token, site, id, fetchFn) {
    return scoreCall(token, route('score', site, id), { headers: hdr(token), cache: 'no-store' }, fetchFn);
  }
  function postStudy(token, site, id, fetchFn) {
    return scoreCall(token, route('study', site, id), { method: 'POST', headers: hdr(token, { 'Content-Type': 'application/json' }), body: JSON.stringify({ schema: 1 }), cache: 'no-store' }, fetchFn);
  }
  // The finish (CONTRACT.md v13, POST /v1/study/<site>/<id>/finished): `body` {schema: 1, reach, covered, length, at,
  // studied, language} -> {status: 'ok', done, off, none} | busy (503: no library, another one, its landing coming) |
  // offline | badtoken | {status: 'rejected', why} (400, or a Surasura without the route)
  async function postFinished(token, site, id, body, fetchFn) {
    const r = await scoreCall(token, route('study', site, id) + '/finished', { method: 'POST', headers: hdr(token, { 'Content-Type': 'application/json' }), body: JSON.stringify(body), cache: 'no-store' }, fetchFn);
    if (r.status === 'ok') return { status: 'ok', done: r.answer.done === true, off: r.answer.off === true, none: r.answer.none === true };
    if (r.status === 'unsupported' || r.status === 'refused') return { status: 'rejected', why: r.why || 'no such route' };
    return r;
  }
  // `first()`, then `again()` every `every` ms while it answers `pending` and `open()` holds, `max` ms at most.
  // `step(pending answer)` hears each pending answer. -> the last answer; {status: 'late', pending} once `max` ran out;
  // {status: 'closed'} once `open()` turned false (the popup went: nothing more is asked).
  const PENDING_EVERY = 2000, PENDING_MAX = 60000;
  async function untilDone(first, again, o = {}) {
    const every = o.every || PENDING_EVERY, max = o.max || PENDING_MAX;
    const sleep = o.sleep || realSleep, now = o.now || Date.now, open = o.open || (() => true);
    const t0 = now();
    let r = await first();
    while (r && r.status === 'pending') {
      if (o.step) o.step(r);
      if (now() - t0 + every > max) return { status: 'late', pending: r.pending };
      await sleep(every);
      if (!open()) return { status: 'closed' };
      r = await again();
    }
    return r;
  }

  const api = { WAITS, PORTS, HELLO_MS, JOBS_MS, bounded, keptPort, keepPort, hello, forgetToken, pairAsk, pairClaim, post, deliver, flush, keyOf, fitQueue, byteSize, MAX_QUEUE_BYTES, buildPayload, getJobs, STATS_MS, getStats, postClip, postDone, postYoutube, youtubeRisk, putBack, markWord, undoMark, postWatched, postWatchLog, SYNC,
    SCORE_MS, postScore, getScore, postStudy, postFinished, untilDone, PENDING_EVERY, PENDING_MAX };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.SurasuraDelivery = api;
})(typeof self !== 'undefined' ? self : globalThis);
