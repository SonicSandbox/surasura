// Offscreen document: lives while a batch runs, so closing the popup does not end the recording.
// Records the tab's picture + sound (tabCapture stream) one clip per line and posts it to Surasura. One recorder for
// both: Record now's run in the tab he pressed in (`here`), Record by itself's in Ukai's own window. The background
// does what differs at the start (captureLive) and the end (runEnded: his tab goes back, Ukai's window closes).
const D = self.SurasuraDelivery;
const W = self.SurasuraWalk;
const log = (...a) => globalThis.UKAI_DEBUG && console.log('[surasura]', ...a);

let status = { state: 'idle' };
let stopFlag = false;
let stopWhy = null; // the words a Stop gives the lines it leaves (the background's: he left or closed the tab)
let whyPending = null; // the capture ended: which words, once the background said whether the tab is still there
let run = 0; // which run: a late answer about an earlier run's capture never words the next one
// the words, once known (the walk asks when it hands back the lines a Stop left)
const whyNow = async () => { if (whyPending) await whyPending; return stopWhy; };

const relay = (msg) => chrome.runtime.sendMessage(Object.assign({ to: 'background' }, msg));
// the run log (the background keeps it in chrome.storage.local; ⚙ → Copy run log): never awaited, never stops a run
const runLog = (ev, data) => { relay({ type: 'runLog', src: 'rec', ev, data: data || {}, t: Date.now() }).catch(() => {}); };
const trackState = (stream) => (stream ? stream.getTracks().map((t) => t.kind + ':' + t.readyState + (t.muted ? '/muted' : '')).join(' ') : 'none');

// The tab's capture: its picture and sound, which then no longer reach the speakers. Held for a whole run, it also keeps
// the page visible to itself while he works in other tabs or windows or minimizes them (PROBE.md 2a, 2c).
const capture = (streamId) => navigator.mediaDevices.getUserMedia({
  audio: { mandatory: { chromeMediaSource: 'tab', chromeMediaSourceId: streamId } },
  video: { mandatory: { chromeMediaSource: 'tab', chromeMediaSourceId: streamId, maxWidth: 1280, maxHeight: 720, maxFrameRate: 30 } },
});

const until = (ms) => { const end = Date.now() + ms; return () => Date.now() > end; };

// the capture is live: the tab may sound (only into the capture). The capture ending (the tab closed, or Chrome ended
// it by itself): the tab is muted again at once and the run stops at once, with words that say which, so the lines left
// are never reported failed for another reason. Closing the tab ends the capture here before the background's "the tab
// was closed" arrives: the background is asked. (A track Ukai stops itself fires no 'ended'.) Mute / unmute: logged.
async function holding(m, stream) {
  stream.getTracks().forEach((t) => {
    t.onended = () => {
      runLog('capture-ended', { track: t.kind, tracks: trackState(stream) });
      relay({ type: 'muteTab', tabId: m.tabId, on: true }).catch(() => {});
      if (!stopFlag && !stopWhy && !whyPending) {
        const mine = run;
        whyPending = relay({ type: 'tabAlive', tabId: m.tabId }).catch(() => null).then((a) => {
          if (mine !== run) return;
          if (!stopWhy) {
            stopWhy = a && a.alive === true ? 'stopped (the tab\'s recording ended by itself)'
              : a && a.why ? 'stopped (you left the tab)' : 'stopped (the tab was closed)';
          }
          runLog('capture-ended-why', { why: stopWhy });
        });
      }
      stopFlag = true;
    };
    t.onmute = () => runLog('capture-muted', { track: t.kind });
    t.onunmute = () => runLog('capture-unmuted', { track: t.kind });
  });
  await relay({ type: 'captureLive', tabId: m.tabId });
  runLog('capture-live', { tracks: trackState(stream) });
}

// the run is over: the tab muted first (once the tracks stop its sound would come back to the speakers), then let go
async function release(m, stream) {
  runLog('release', { tracks: trackState(stream) });
  await relay({ type: 'muteTab', tabId: m.tabId, on: true }).catch(() => {});
  if (stream) stream.getTracks().forEach((t) => t.stop());
  relay({ type: 'runEnded', tabId: m.tabId }).catch(() => {});
}

async function startBatch(m) {
  stopFlag = false;
  stopWhy = null;
  whyPending = null;
  run++;
  const here = !!m.here;
  status = { state: 'running', here, message: 'Starting…' };
  runLog('run-start', { here, jobs: (m.jobs || []).map((j) => ({ job: j.job, video: j.video_id, lines: (j.lines || []).length })) });
  let stream, ctx;
  try {
    stream = await capture(m.streamId);
    // Silent by design: tabCapture takes the tab's sound away from the speakers and nothing plays it back.
    ctx = new AudioContext();

    // quality: was anything but silence / a black picture recorded during this clip?
    const an = ctx.createAnalyser();
    const sink = ctx.createGain(); // gain 0: keeps the analyser running without a sound
    sink.gain.value = 0;
    ctx.createMediaStreamSource(stream).connect(an);
    an.connect(sink);
    sink.connect(ctx.destination);
    const abuf = new Float32Array(an.fftSize);
    let peak = 0, sampler = null;
    const vid = document.createElement('video');
    vid.muted = true;
    vid.srcObject = new MediaStream(stream.getVideoTracks());
    await vid.play();
    const cv = document.createElement('canvas');
    cv.width = 64; cv.height = 36;
    const cg = cv.getContext('2d', { willReadFrequently: true });
    let bright = 0;
    const sample = () => {
      an.getFloatTimeDomainData(abuf);
      for (const v of abuf) peak = Math.max(peak, Math.abs(v));
      if (vid.videoWidth) {
        const w = vid.videoWidth, h = vid.videoHeight;
        cg.drawImage(vid, w * 0.2, h * 0.2, w * 0.6, h * 0.6, 0, 0, 64, 36);
        const d = cg.getImageData(0, 0, 64, 36).data;
        for (let i = 0; i < d.length; i += 4) bright = Math.max(bright, d[i], d[i + 1], d[i + 2]);
      }
    };

    const mime = ['video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm'].find((t) => MediaRecorder.isTypeSupported(t));
    let rec, chunks;
    const recorder = {
      start() {
        chunks = []; peak = 0; bright = 0;
        sampler = setInterval(sample, 200);
        rec = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 1500000, audioBitsPerSecond: 96000 });
        rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
        return new Promise((res) => { rec.onstart = res; rec.start(500); });
      },
      quality() { return { silent: peak < 1e-4, black: bright < 16 }; },
      stop() {
        clearInterval(sampler);
        return new Promise((res) => {
          if (!rec || rec.state === 'inactive') return res(new Blob(chunks || [], { type: 'video/webm' }));
          rec.onstop = () => res(new Blob(chunks, { type: 'video/webm' }));
          rec.stop();
        });
      },
    };
    await holding(m, stream);
    const page = async (op, args) => {
      const r = await relay({ type: 'page', tabId: m.tabId, op, args });
      if (!r || r.error) throw new Error((r && r.error) || 'no answer from the page');
      return r.result;
    };
    const env = {
      now: () => Date.now(),
      sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
      shouldStop: () => stopFlag,
      stopWhy: whyNow,
      onProgress: (p) => { status = { state: 'running', here, progress: p }; log('progress', JSON.stringify(p)); },
      navigate: (url) => relay({ type: 'navigate', tabId: m.tabId, url }),
      settled: (ok) => relay({ type: 'settled', tabId: m.tabId, ok }),
      // every track still live: a capture whose sound (or picture) ended records nothing worth a card
      streamAlive: () => stream.getTracks().length > 0 && stream.getTracks().every((t) => t.readyState === 'live'),
      log: (ev, data) => runLog(ev, Object.assign({ tracks: trackState(stream) }, data)),
      player: {
        seek: (t) => page('seek', { t }), play: () => page('play'), pause: () => page('pause'), playVideo: () => page('playVideo'),
        hideUi: () => page('hideUi'), showUi: () => page('showUi'),
        state: () => page('state'),
      },
      recorder,
      api: {
        postClip: (job, n, blob, s, e) => D.postClip(m.token, job.job, n, blob, s, e, fetch, undefined, () => stopFlag),
        // a Stop cuts the done's busy retries; the done after a Stop (`quick`) tries about 15 s, then leaves the lines waiting
        postDone: (job, failed, quick) => D.postDone(m.token, job.job, failed, fetch, undefined, quick ? until(15000) : () => stopFlag, job.rev),
        openFailed: async (job) => ((await relay({ type: 'openFailed', job: job.job })) || {}).count || 0,
        opened: (job) => relay({ type: 'openOk', job: job.job }),
      },
    };
    const r = await W.runBatch(m.jobs, env);
    await whyNow();
    log('batch finished:', JSON.stringify(r));
    runLog('run-end', { status: r.status, why: stopWhy || undefined, tracks: trackState(stream) });
    status = { state: 'finished', at: Date.now(), result: Object.assign(r, stopWhy ? { why: stopWhy } : {}) };
  } catch (e) {
    log('batch failed:', e);
    runLog('run-error', { error: String((e && e.message) || e) });
    status = { state: 'finished', at: Date.now(), result: { status: 'error', message: String((e && e.message) || e), results: [] } };
  } finally {
    if (ctx) ctx.close();
    await release(m, stream);
  }
}

// EXPERIMENTAL: send a whole Netflix season (see src/season.js) in the tab he pressed in. Records nothing: the capture
// is held only so the tab stays silent and keeps playing while he is elsewhere.
async function startSeason(m) {
  stopFlag = false;
  stopWhy = null;
  whyPending = null;
  run++;
  status = { state: 'running', here: true, progress: { kind: 'season', i: 0, n: m.episodes.length, title: '', done: 0 } };
  let stream = null;
  const ask = async (msg) => {
    const r = await relay({ type: 'content', tabId: m.tabId, msg });
    if (!r || r.error) throw new Error((r && r.error) || 'no answer from the page');
    return r;
  };
  const page = async (op, args) => (await ask({ type: 'player', op, args })).result;
  const hi = await D.hello(fetch).catch(() => null); // artwork only when Surasura says its cover download is on
  const covers = !!(hi && hi.covers === true);
  const env = {
    now: () => Date.now(),
    sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
    shouldStop: () => stopFlag,
    onProgress: (p) => { status = { state: 'running', here: true, progress: p }; },
    navigate: (url) => relay({ type: 'navigate', tabId: m.tabId, url }),
    settled: (ok) => relay({ type: 'settled', tabId: m.tabId, ok }),
    tabAlive: async () => ((await relay({ type: 'tabAlive', tabId: m.tabId })) || {}).alive !== false,
    getState: () => ask({ type: 'getState' }),
    getCues: (key) => ask({ type: 'getCues', key }),
    getMeta: async () => (await ask({ type: 'getMeta' })).meta,
    getCover: async () => (covers ? (await ask({ type: 'getCover' })).cover : null),
    play: () => page('play'), pause: () => page('pause').catch(() => {}), mute: (on) => page('mute', { on }),
    playerReady: async () => { const s = await page('state'); return s && s.ok && s.apiReady && s.readyState >= 2; },
    build: (st, track, cues, meta, cover) => D.buildPayload(st, track, cues,
      { title: meta && meta.title, show: meta && meta.show, season: meta && meta.season, episode: meta && meta.episode }, cover),
    post: (payload) => D.post(payload, m.token, fetch),
  };
  try {
    stream = await capture(m.streamId);
    await holding(m, stream);
    const r = await self.SurasuraSeason.walkSeason({ episodes: m.episodes, language: m.language }, env);
    await whyNow();
    log('season finished:', JSON.stringify(r));
    status = { state: 'finished', at: Date.now(), result: { kind: 'season', status: r.status, results: r.results, message: r.message || stopWhy || undefined } };
  } catch (e) {
    status = { state: 'finished', at: Date.now(), result: { kind: 'season', status: 'error', message: String((e && e.message) || e), results: [] } };
  } finally {
    await release(m, stream);
  }
}

chrome.runtime.onMessage.addListener((m, _s, reply) => {
  if (!m || m.to !== 'offscreen') return false;
  if (m.type === 'startSeason') {
    if (status.state === 'running') { reply({ ok: false, why: 'already running' }); return false; }
    startSeason(m);
    reply({ ok: true });
  } else if (m.type === 'start') {
    if (status.state === 'running') { reply({ ok: false, why: 'already running' }); return false; }
    // a {to: 'offscreen'} message skips the background's own check: ask it before capturing anything
    const was = status;
    status = { state: 'running', message: 'Starting…' }; // no second start while the background answers
    relay({ type: 'tabAlive', tabId: m.tabId }).then((a) => {
      if (!a || a.alive !== true) { // only a yes: an error reply (no `alive`) is no
        status = was;
        reply({ ok: false, why: (a && a.why) || 'Ukai records only in the tab you pressed Record now in, or in its own window.' });
        return;
      }
      startBatch(m);
      reply({ ok: true });
    }, (e) => { status = was; reply({ ok: false, why: String((e && e.message) || e) }); });
    return true; // async reply
  } else if (m.type === 'stop') {
    // the first Stop's words; also one that lands while the capture's end is still being asked about (the tab closed)
    if (m.why && !stopWhy && (!stopFlag || whyPending)) stopWhy = String(m.why);
    if (status.state === 'running') runLog('stop', { why: m.why || 'Stop pressed', first: !stopFlag });
    stopFlag = true;
    reply({ ok: true });
  } else if (m.type === 'status') {
    reply(status);
  }
  return false;
});
