// Popup: jobs waiting in Surasura, start / stop / progress of a recording batch.
// The ? words of a run in his tab (Record now's, the season walk's: popup.js uses them too)
const RECORD_HERE = 'One press: this tab records the picked lines, muted, then comes back here. Leave it open and don\'t ' +
  'click in it. Other tabs and windows are fine. Don\'t play Netflix elsewhere meanwhile.';
const RUNNING_HERE = 'This tab records by itself, muted: leave it open and don\'t click in it. Other tabs and windows are ' +
  'fine. Don\'t play Netflix elsewhere meanwhile.';
const SEASON_HERE = 'This tab walks the season by itself, muted: leave it open and don\'t click in it. Other tabs and ' +
  'windows are fine.';
async function initMining(tab, st) {
  const box = document.getElementById('mining');
  const D = self.SurasuraDelivery;
  const A = self.SurasuraAuto;
  const Q = self.UkaiHint;
  // the box is drawn again only when what it shows changed (a click on a checkbox or a pressed button is kept)
  let shown = null;
  const say = (html, key) => {
    if (key !== undefined && key === shown) return;
    shown = key === undefined ? null : key;
    box.hidden = false;
    box.replaceChildren(...html);
  };
  const hide = () => { shown = 'hidden'; box.hidden = true; };
  const el = (tag, text, props) => Object.assign(document.createElement(tag), { textContent: text || '' }, props || {});

  // the tabs Ukai opened itself (background keeps this in session storage); `lent`: the tab a Record now runs in
  const { own, auto, lent } = await chrome.storage.session.get(['own', 'auto', 'lent']).catch(() => ({}));
  const ownIds = Object.keys(own || {}).map(Number);
  const isOwn = !!tab && ownIds.includes(tab.id);
  const isLent = !!tab && !!lent && lent.tabId === tab.id;
  // Record by itself's window waiting for its one click: this press, the one Chrome needs to let Ukai record that
  // tab, starts it all: no second press
  const first = isOwn && auto && auto.tabId === tab.id && !auto.started ? auto.job : undefined;
  let autoStart = first !== undefined;
  const H = self.SurasuraHosts;
  const onSite = !!tab && H.isSiteUrl(tab.url, H.siteHosts(chrome.runtime.getManifest()));

  // the recorder answers at once when it is there; never waited on for good (the box would never be drawn)
  const offStatus = () => D.bounded(chrome.runtime.sendMessage({ to: 'offscreen', type: 'status' }), 5000).catch(() => null);

  // the last run's result: shown for RESULT_MS after it ended, until its × is pressed (`resultSeen`, session storage)
  const RESULT_MS = 5 * 60 * 1000;
  const fresh = async (bs) => {
    if (!(bs && bs.state === 'finished' && bs.at && Date.now() - bs.at < RESULT_MS)) return false;
    const { resultSeen } = await chrome.storage.session.get('resultSeen').catch(() => ({}));
    return resultSeen !== bs.at;
  };

  // -> the ms until the next look (it keeps looking while the popup is open: nothing needs opening again)
  async function render() {
    if (starting) return 1000; // the start's own words stay until the recorder answers (never "Record N clips" meanwhile)
    const bs = await offStatus();
    if (bs && bs.state === 'running') { renderRunning(bs); return 1000; }
    const { token } = await chrome.storage.local.get('token');
    const j = await D.getJobs(token, fetch);
    const res = (await fresh(bs)) ? bs : null;
    const key = JSON.stringify([bs && bs.state, res && res.at, j.status, (j.jobs || []).map((x) => [x.job, x.lines.length]), startErr]);
    if (key === shown) return 2000;
    renderIdle(res, j, token, key);
    return 2000;
  }

  // capture this tab (opening the popup on it is Chrome's leave to) and hand the batch to the offscreen recorder: in
  // Ukai's own window (startBatch), or in his tab, which the run then uses and gives back (startHere)
  // (a start that failed says why at the top of the box until the next press: `startErr`)
  let starting = false, startErr = null;
  async function start(order, token) {
    starting = true;
    startErr = null;
    try { startErr = await startNow(order, token); } catch (e) { startErr = ['✗ Couldn\'t start', String((e && e.message) || e)]; }
    starting = false;
    shown = null;
    render();
  }
  // -> null, or [words, why] when it did not start
  async function startNow(order, token) {
    let streamId;
    try {
      streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: tab.id });
    } catch (e) {
      return ['✗ Couldn\'t record this tab', e.message];
    }
    const msg = isOwn ? { type: 'startBatch', tabId: tab.id, streamId, token, jobs: order }
      : { type: 'startHere', kind: 'record', tabId: tab.id, streamId, token, jobs: order };
    let r;
    try {
      r = await toBackground(msg, 20000);
    } catch (e) {
      return ['✗ Couldn\'t start', bgWhy(e)];
    }
    if (!r || !r.ok) return ['✗ Couldn\'t start', (r && r.why) || 'no answer'];
    return null;
  }

  const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + 's'}`;
  const cap = (t) => String(t).charAt(0).toUpperCase() + String(t).slice(1);

  // the result as one line (its reasons behind the ?) with a × that puts it away
  function resultRow(bs) {
    const d = describe(bs.result);
    const row = el('div', '', { className: 'result ' + d.cls });
    const words = el('span', d.text);
    if (d.hint) words.append(Q.mark(d.hint));
    const x = el('button', '×', { className: 'x' });
    x.dataset.hint = 'Close';
    x.setAttribute('aria-label', 'Close');
    x.onclick = async () => {
      Q.hide();
      await chrome.storage.session.set({ resultSeen: bs.at }).catch(() => {});
      shown = null;
      render();
    };
    row.append(words, x);
    return row;
  }

  function renderIdle(res, j, token, key) {
    const parts = [];
    if (autoStart && j.status === 'ok' && j.jobs.length) {
      autoStart = false; // once
      say([Q.line(`🎬 Recording ${plural(j.jobs.length, 'episode')}…`)]);
      start(A.order(j.jobs, first), token);
      return;
    }
    if (startErr) parts.push(Q.line(startErr[0], startErr[1], 'bad'));
    if (res) parts.push(resultRow(res));
    // not paired, or a token Surasura no longer knows: the Connect box at the top says it (and asks again) — one line
    // for it, never a second one here
    if (j.status === 'badtoken' && self.ukaiPair) self.ukaiPair.need();
    if (j.status !== 'ok' || !j.jobs.length) {
      if (parts.length) say(parts, key);
      else hide();
      return;
    }
    const lines = j.jobs.reduce((n, x) => n + x.lines.length, 0);
    const here = isOwn && st && j.jobs.find((x) => x.site === st.site && x.video_id === st.videoId);
    if (isOwn && !here) {
      parts.push(Q.line('⏳ This page isn\'t a waiting episode yet', `Wait for the player to load, then open Ukai again. Page: ${st ? st.site + ' ' + st.videoId : 'not readable yet'}; waiting: ${j.jobs.map((x) => x.site + ' ' + x.video_id).join(', ')}.`, 'bad'));
    }
    if (here) {
      // Ukai's window opened by hand or after a failed start: one press records them all
      const others = j.jobs.filter((x) => x !== here);
      parts.push(Q.line(`🎬 ${plural(j.jobs.length, 'episode')} · ${plural(lines, 'line')}`));
      const cb = el('input', '', { type: 'checkbox', id: 'cont', checked: true });
      if (others.length) {
        const lab = el('label', ` + the other ${plural(others.length, 'episode')}`, { className: 'check' });
        lab.prepend(cb);
        parts.push(lab);
      }
      const b = el('button', `Record ${plural(here.lines.length, 'clip')}`);
      b.dataset.hint = here.title;
      b.onclick = async () => {
        b.disabled = true;
        await start([here].concat(others.length && cb.checked ? others : []), token);
      };
      parts.push(b);
    } else {
      if (!onSite) {
        parts.push(Q.line(`🎬 ${plural(j.jobs.length, 'episode')} · ${plural(lines, 'line')}`));
        parts.push(Q.line('▶ Record from a Netflix or Disney+ tab', 'Open Ukai on one: Record now records there, then brings it back.', 'muted'));
        return say(parts, key);
      }
      parts.push(Q.line(`🎬 ${plural(j.jobs.length, 'episode')} · ${plural(lines, 'line')}`, RECORD_HERE));
      const b = el('button', 'Record now');
      b.onclick = async () => {
        // a job's address comes from Surasura: only ever open it on one of this extension's own sites
        // why it did not start stays at the top of the box (`startErr`), through the box's redraws, until the next press
        const refuse = (words, why) => { startErr = [words, why]; shown = null; return render(); };
        const bad = j.jobs.find((x) => !H.isSiteUrl(x.url, H.siteHosts(chrome.runtime.getManifest())));
        if (bad) return refuse('✗ Not recorded: not a site Ukai works on', `Surasura sent an address that is not one of the sites Ukai works on (${bad.title}).`);
        // Netflix and Disney+ play one video at a time: a video in another of his tabs would stop this one
        const other = H.watchTabs(await chrome.tabs.query({ url: ['*://*.netflix.com/*', '*://*.disneyplus.com/*'] }), ownIds.concat([tab.id]));
        if (other.length) return refuse('⚠ Close the video in your other tab first', 'Netflix and Disney+ play one video at a time. Ukai records here, in this tab.');
        b.disabled = true;
        say([Q.line(`🎬 Recording ${plural(j.jobs.length, 'episode')}…`)]);
        // the episode on this page first (no walk away from it and back), then the rest as Surasura lists them
        const mine = st && j.jobs.find((x) => x.site === st.site && x.video_id === st.videoId);
        await start(A.order(j.jobs, mine ? mine.job : undefined), token);
      };
      parts.push(b);
    }
    say(parts, key);
  }

  let line = null; // the running box's progress line, updated in place (its Stop stays pressed)
  function renderRunning(bs) {
    const p = bs.progress || {};
    const season = p.kind === 'season';
    const text = season ? `📺 Season walk · ${p.i}/${p.n} · ${p.done} sent` : p.opening ? `🎬 Opening ${p.title}…`
      : `🎬 ${p.jobs > 1 ? `${p.jobIndex}/${p.jobs} · ` : ''}line ${p.line || 0}/${p.lines || 0}${p.again ? ' · again' : ''} · ✓${p.recorded || 0} ✗${p.failed || 0}`;
    if (shown === 'running' && line) { line.firstChild.textContent = text; return; }
    line = Q.line(text, season ? SEASON_HERE + ' You can close this popup.'
      : bs.here ? RUNNING_HERE + ' You can close this popup.'
        : 'Ukai\'s small window works by itself: don\'t close it, and don\'t start a video on Netflix meanwhile. You can close this popup.');
    const stop = el('button', 'Stop');
    stop.onclick = () => { chrome.runtime.sendMessage({ to: 'offscreen', type: 'stop' }).catch(() => {}); stop.disabled = true; };
    say([line, stop], 'running');
  }

  // -> {text, hint, cls}: one short line, the reasons behind the ?
  function describe(r) {
    if (r.kind === 'season') {
      const ok = r.results.filter((x) => x.ok).length;
      const bad = r.results.filter((x) => !x.ok).map((x) => `${x.id}: ${x.why}`);
      const head = r.status === 'done' ? '✓' : r.status === 'stopped' ? '■ Stopped ·' : '⚠ Stopped ·';
      return { text: `${head} season: ${ok} sent` + (bad.length ? ` · ${bad.length} failed` : ''),
        hint: bad.slice(0, 4).concat(r.message ? [r.message] : []).join('\n'), cls: r.status === 'done' && !bad.length ? 'ok' : 'bad' };
    }
    const res = r.results || [];
    const done = res.reduce((n, x) => n + x.recorded, 0);
    // a stuck episode's lines all still wait (`left`): none of them is a failure
    const kept = res.filter((x) => x.status !== 'stuck');
    const failed = kept.reduce((n, x) => n + x.failed.length, 0);
    const left = res.reduce((n, x) => n + (x.status === 'stuck' ? x.left || 0 : 0), 0);
    // why, by reason (the same words go to Surasura in `done`)
    const why = {};
    for (const x of kept) for (const f of x.failed) why[f.why] = (why[f.why] || 0) + 1;
    const reasons = Object.entries(why).map(([w, n]) => `${n} × ${w}`);
    for (const x of res.filter((y) => y.status === 'stuck')) {
      reasons.push(`${plural(x.left || 0, 'line')} still wait: ${x.why || 'the player would not play'}. Record now tries again; ` +
        'clips already sent become cards once the episode is finished.');
    }
    const base = `${plural(done, 'clip')}` + (failed ? ` · ${failed} failed` : '') + (left ? ` · ${left} wait` : '');
    const go = 'Lines not done still wait: press Record now to go on.';
    // anything short of a clean run: where to get what happened, to send it
    const LOG = 'What happened, step by step: ⚙ → Copy run log.';
    const w = (head, extra, cls) => ({ text: head + base, hint: [extra].concat(reasons, cls === 'bad' ? [LOG] : []).filter(Boolean).join('\n'), cls });
    // lines a Stop handed back (`closed`): Surasura makes the cards from the clips now; those lines come with the next mine
    const closed = res.reduce((n, x) => n + (x.closed || 0), 0);
    const cards = closed ? 'Surasura makes cards from the clips now; the lines not recorded come back when you mine again.' : '';
    if (r.status === 'done') return w(left ? '⚠ ' : '✓ ', '', failed || left ? 'bad' : 'ok');
    if (r.status === 'stopped') return w('■ Stopped · ', [r.why && r.why !== 'stopped' ? cap(r.why) + '.' : '', cards || go].filter(Boolean).join(' '), 'bad');
    if (r.status === 'aborted') return w('⚠ Surasura stopped answering · ', 'It was busy or closed after several tries. What it got is kept. ' + go, 'bad');
    if (r.status === 'needs-click') return w('⚠ Press Record now to go on · ', r.message, 'bad');
    if (r.status === 'ended') return w('■ Recording ended · ', (r.why && r.why !== 'stopped' ? cap(r.why) + '. ' : 'The tab or Ukai\'s window was closed. ') + (cards || go), 'bad');
    return w('⚠ Stopped by an error · ', r.message || '', 'bad');
  }

  (async function loop() {
    try { if (!(chrome.runtime && chrome.runtime.id)) return; } catch (e) { return; } // reloaded under the popup: stop
    let wait = 2000;
    try { wait = await render(); } catch (e) { /* the next look tries again */ }
    setTimeout(loop, wait);
  })();
  return { own: isOwn || isLent, refresh: () => { shown = null; return render(); } };
}
