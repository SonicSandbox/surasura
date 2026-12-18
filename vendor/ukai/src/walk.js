// The mining walk: for each wanted line, seek, play, record, post the clip. Pure logic over an `env`
// (player, recorder, api, clock) so it can be tested with fakes; offscreen/offscreen.js supplies the real ones.
//
// env = {
//   player:   {seek(t), play(), pause(), state() -> {ok, t, paused, seeking, readyState, url, blocker, apiReady},
//              playVideo()? -> {ok} | {error}  (the <video> element's own play(), the last try when the site's play does nothing)}
//   recorder: {start() -> Promise, stop() -> Promise<{size}>}      (one clip at a time)
//   api:      {postClip(job, n, blob, start, end) -> 'ok'|'gone'|'toolarge'|'abort',
//              postDone(job, failed, quick) -> bool   (a Stop cuts its retries short; `quick`: the done after a Stop, a
//              few seconds of tries, never cut by the Stop itself),
//              openFailed(job)? -> the episode's failed opens so far, this one counted, across runs,
//              opened(job)? (its count goes)}
//   (postClip / postDone -> 'abort' / false while env.shouldStop() count as a Stop)
//   navigate(url), settled(ok)? (an episode's opening is over), streamAlive() -> bool, sleep(ms), now() -> ms,
//   shouldStop() -> bool, stopWhy()? -> (a promise of) the words a Stop gives the lines it leaves ('stopped' when none),
//   onProgress(p),
//   log(ev, data)?  (the run log: each line's start, stop and reason)
// }
(function (root) {
  const MAX_CLIP = 40 * 1024 * 1024;
  const GIVE_UP_AFTER = 3; // consecutive failed lines in one job, by kind:
  // the player's moods (TRANSIENT): the episode is opened again, at most REOPENS times; then its lines are left waiting
  // (never reported failed). The rest (a black picture, silence: a browser setting): the rest of the episode is
  // reported failed with that advice, as each line would record the same.
  const REOPENS = 2;
  const STOP = { stop: true };
  const ABORT = { abort: true };
  const END = { ended: true }; // the recorded tab / its capture is gone: stop as a Stop does
  const OPEN_TRIES = 3; // an episode that would not open this often, across runs (removed, another region): given up
  const CANT_OPEN = 'couldn\'t open the episode (tried ' + OPEN_TRIES + ' times)';
  // a failure worth a second try at the end of the job (the player's moods), not one a second try repeats (a black
  // picture, silence, a clip too large)
  const TRANSIENT = /^(seek failed|play did not start|playback stalled|player blocked|timed out|error:|the site moved on)/;
  // the site playing another video in the tab by itself (Netflix's next episode at an episode's end) this often in one
  // job: each time the walk takes the tab back to its episode; then its lines are left waiting
  const MOVES = 5;
  const MOVED = 'the site moved on to another video';
  const say = (env, ev, data) => { if (env.log) { try { env.log(ev, data || {}); } catch (e) { /* never stops a run */ } } };
  // an address shows this video: its id in the path (a query string may hold other ids)
  const shows = (url, id) => { let p; try { p = new URL(String(url)).pathname; } catch (e) { p = String(url).split('?')[0]; } return p.includes(id); };
  // the page shows this job's video: false only when its address says another one (no answer reads as yes)
  const onJob = (s, job) => !(s && s.ok && s.url) || shows(s.url, job.video_id);

  async function waitFor(env, pred, timeoutMs, step) {
    const t0 = env.now();
    for (;;) {
      if (env.shouldStop()) throw STOP;
      const v = await pred();
      if (v) return v;
      if (env.now() - t0 > timeoutMs) return null;
      await env.sleep(step || 100);
    }
  }

  const blockerNote = (s) => (s && s.blocker ? ` (${s.blocker})` : '') +
    (s && s.visibility ? ` [t=${Number(s.t).toFixed(1)}${s.paused ? ', paused' : ''}, readyState=${s.readyState}, page ${s.visibility}]` : '');

  const landed = (x, target) => x.ok && !x.seeking && x.readyState >= 3 && Math.abs(x.t - target) <= 3 && x;

  // Play from `base` until the picture moves, in three bounded tries (15 s at most): the site's play; then, still
  // paused, its play again, or, playing but not moving, a fresh seek and its play; last, the <video> element's own
  // play(), whose refusal (an autoplay rule) is named. -> {s} | {why}
  async function startPlaying(P, env, target, base) {
    let refused = '';
    for (let i = 0; i < 3; i++) {
      if (i === 1) {
        const x = await P.state().catch(() => null);
        if (x && x.ok && !x.paused) {
          await P.seek(target).catch(() => {});
          const s = await waitFor(env, async () => landed(await P.state(), target), 5000);
          if (s) base = s.t;
        }
      }
      // a refusal (Disney+'s play is the element's own: NotAllowedError) or a page that did not answer is a try, named
      const refuse = (e) => { refused = ' (' + String((e && e.message) || e) + ')'; };
      if (i === 2 && P.playVideo) {
        const r = await P.playVideo().catch((e) => ({ error: String((e && e.message) || e) }));
        if (r && r.error) refused = ' (' + r.error + ')';
      } else await P.play().catch(refuse);
      const s = await waitFor(env, async () => {
        const x = await P.state();
        return x.ok && !x.paused && !x.seeking && x.readyState >= 3 && x.t >= base + 0.15 && x;
      }, i === 2 ? 4000 : 3000);
      if (s) return { s };
    }
    return { why: 'play did not start' + refused + blockerNote(await P.state()) };
  }

  async function recordLine(job, line, env) {
    // everything but the video is hidden from before the seek until the clip is done (also on failure / Stop)
    if (env.player.hideUi) await env.player.hideUi().catch(() => {});
    try {
      return await recordLineInner(job, line, env);
    } finally {
      if (env.player.showUi) { try { await env.player.showUi(); } catch (e) { /* ignore */ } }
    }
  }

  async function recordLineInner(job, line, env) {
    const P = env.player;
    const target = Math.max(0, line.start - job.pad_before);
    const endT = line.end + job.pad_after;
    await P.pause();
    await P.seek(target);
    const s = await waitFor(env, async () => landed(await P.state(), target), 15000);
    if (!s) return { why: 'seek failed' + blockerNote(await P.state()) };
    const go = await startPlaying(P, env, target, s.t);
    if (!go.s) return { why: go.why };

    await env.recorder.start();
    let recording = true;
    try {
      const first = await P.state();
      const clipStart = first.t;
      let last = clipStart, lastMove = env.now(), cur = first;
      const deadline = env.now() + Math.max(0, endT - clipStart) * 2000 + 15000;
      while (cur.t < endT) {
        if (env.shouldStop()) throw STOP;
        if (cur.t > last + 0.01) { last = cur.t; lastMove = env.now(); }
        else if (env.now() - lastMove > 6000) return { why: 'playback stalled' + blockerNote(cur) };
        if (!cur.ok || cur.blocker) return { why: 'player blocked' + blockerNote(cur) };
        if (!onJob(cur, job)) return { why: MOVED };
        if (env.streamAlive && !env.streamAlive()) throw END; // the capture ended mid-clip: nothing worth posting
        if (env.now() > deadline) return { why: 'timed out while recording' };
        await env.sleep(100);
        cur = await P.state();
      }
      const clipEnd = cur.t;
      recording = false;
      const blob = await env.recorder.stop();
      await P.pause();
      if (blob.size > MAX_CLIP) return { why: 'clip too large' };
      if (!blob.size) return { why: 'empty recording' };
      const q = env.recorder.quality ? await env.recorder.quality() : {};
      const tip = ' - turn off hardware/graphics acceleration in the browser settings and restart it';
      if (q.black) return { why: 'recorded a black picture' + tip };
      if (q.silent) return { why: 'recorded exact silence' + tip };
      const r = await env.api.postClip(job, line.n, blob, clipStart, clipEnd);
      if (r === 'abort') throw env.shouldStop() ? STOP : ABORT; // a Stop during the retries is a Stop, not a failure
      if (r === 'toolarge') return { why: 'clip too large for Surasura' };
      return { ok: true, gone: r === 'gone' };
    } finally {
      if (recording) { try { await env.recorder.stop(); } catch (e) { /* ignore */ } }
      try { await P.pause(); } catch (e) { /* ignore */ }
    }
  }

  const postDoneSafe = (env, job, failed, quick) => Promise.resolve().then(() => env.api.postDone(job, failed, quick)).catch(() => false);

  async function tryLine(job, line, env) {
    say(env, 'line', { job: job.job, n: line.n, start: line.start, end: line.end });
    let r;
    try {
      r = await recordLine(job, line, env);
    } catch (e) {
      say(env, 'line-cut', { job: job.job, n: line.n, by: e === STOP ? 'stop' : e === ABORT ? 'surasura' : e === END ? 'capture ended' : 'error', why: e && e.message });
      if (e === STOP || e === ABORT || e === END) throw e;
      r = { why: 'error: ' + (e && e.message ? e.message : e) };
    }
    say(env, r.ok ? 'clip' : 'line-failed', r.ok ? { job: job.job, n: line.n, gone: !!r.gone } : { job: job.job, n: line.n, why: r.why });
    return r;
  }

  // Before each line: the site may have moved the tab on to another video by itself (Netflix plays the next episode at
  // an episode's end, the same page changing its address). The walk takes it back to its episode, MOVES times a job.
  // -> null (on it), or a result to return / throw
  async function backOnJob(job, env, st) {
    const s = await env.player.state().catch(() => null);
    if (onJob(s, job)) return null;
    say(env, 'moved-on', { job: job.job, page: pathOf(s.url), moves: st.moves });
    if (st.moves >= MOVES) return { stuck: MOVED };
    st.moves++;
    const o = await openJob(job, env, true);
    if (o.fatal) return { end: true };
    if (!o.ok) return { stuck: o.why };
    return null;
  }
  const pathOf = (url) => { try { const u = new URL(String(url)); return u.hostname + u.pathname; } catch (e) { return '?'; } };

  // -> {status: 'done'|'stopped'|'aborted'|'ended'|'stuck', recorded, failed:[{n,why}], left?, why?, closed?}
  // A failed line never ends the job early: 3 in a row of the player's moods open the episode again (twice at most),
  // and those lines get one more try at the end. A player that still won't play leaves the job 'stuck': no done is
  // posted, so its lines (`left`) stay waiting at Surasura for the next run, never reported failed (its clips become
  // cards once a later run finishes the episode: Surasura makes cards on `done`).
  // A Stop (or the tab / capture gone) after this run sent a clip of the episode: `done` goes at once, every line not
  // recorded failed with the Stop's words (`closed` of them), so Surasura makes the cards from the clips it has now and
  // those lines come back when he mines again. No clip sent yet: nothing is posted, its lines stay waiting.
  async function walkJob(job, env, prog) {
    let failed = [];
    let recorded = 0, streak = 0, hard = 0, hardWhy = '', reopens = 0;
    const st = { moves: 0 };
    const back = async (i) => {
      const b = await backOnJob(job, env, st);
      if (!b) return null;
      if (b.end) throw END;
      return { status: 'stuck', recorded, failed, left: lines.length - i + failed.length, why: b.stuck };
    };
    const got = new Set(); // the lines with a clip at Surasura (or dropped there: `gone`)
    const lines = job.lines;
    const progress = (i, again) => env.onProgress(Object.assign({}, prog, { line: i + 1, lines: lines.length, recorded, failed: failed.length }, again ? { again: true } : {}));
    try {
      for (let i = 0; i < lines.length; i++) {
        if (env.shouldStop()) throw STOP;
        if (!env.streamAlive()) throw END; // window closed / capture ended: do not report the rest as failed
        if (hard >= GIVE_UP_AFTER) {
          failed.push({ n: lines[i].n, why: 'skipped: ' + hardWhy });
          continue;
        }
        if (streak >= GIVE_UP_AFTER) {
          const o = reopens < REOPENS ? await openJob(job, env, true) : { ok: false };
          if (o.fatal) throw END;
          if (!o.ok) return { status: 'stuck', recorded, failed, left: lines.length - i + failed.length, why: 'the player would not play' };
          reopens++;
          streak = 0;
        }
        const moved = await back(i);
        if (moved) return moved;
        progress(i);
        const r = await tryLine(job, lines[i], env);
        if (r.ok) { got.add(lines[i].n); if (!r.gone) recorded++; streak = 0; hard = 0; }
        else {
          failed.push({ n: lines[i].n, why: r.why });
          // the site moving on is no mood of the player: taken back before the next line, never counted towards a reopen
          if (r.why === MOVED) { /* tried again in the second pass */ } else if (TRANSIENT.test(r.why)) { streak++; hard = 0; } else { hard++; hardWhy = r.why; streak = 0; }
        }
      }
      // one more try for the lines the player's moods failed (bounded: one pass)
      const again = failed.filter((f) => TRANSIENT.test(f.why));
      for (let k = 0; k < again.length; k++) {
        if (env.shouldStop()) throw STOP;
        if (!env.streamAlive()) throw END;
        const moved = await back(lines.length);
        if (moved) return moved;
        progress(lines.length - 1, true);
        const r = await tryLine(job, lines.find((l) => l.n === again[k].n), env);
        if (r.ok) {
          got.add(again[k].n);
          if (!r.gone) recorded++;
          failed = failed.filter((f) => f !== again[k]);
        }
      }
    } catch (e) {
      if (e === ABORT) return { status: 'aborted', recorded, failed };
      if (e !== STOP && e !== END) throw e;
      const status = e === STOP ? 'stopped' : 'ended';
      if (!recorded) return { status, recorded, failed };
      const why = (env.stopWhy && (await env.stopWhy())) || 'stopped';
      const named = new Set(failed.map((f) => f.n));
      const rest = lines.filter((l) => !got.has(l.n) && !named.has(l.n)).map((l) => ({ n: l.n, why }));
      const posted = await postDoneSafe(env, job, failed.concat(rest), true);
      return Object.assign({ status, recorded, failed }, posted ? { closed: rest.length } : {});
    }
    if (!(await env.api.postDone(job, failed))) {
      if (!env.shouldStop()) return { status: 'aborted', recorded, failed };
      await postDoneSafe(env, job, failed, true); // Stop pressed while the done waited on a busy Surasura: once more, briefly
      return { status: 'stopped', recorded, failed };
    }
    return { status: 'done', recorded, failed };
  }

  // Make the tab show this job's video, paused. `fresh`: load the page again even when it shows it (a player that
  // stopped playing). Waits for the site's player too, also when the page already shows the episode: the one click
  // can start a run a second after Ukai's window opened, before Netflix's player answers. -> {ok} | {ok:false, why, fatal?}
  async function openJob(job, env, fresh) {
    let o = null;
    try {
      o = await openJobInner(job, env, fresh);
      return o;
    } finally {
      // the tab's address may move by itself while an episode opens (the site's redirects): over now, either way
      if (env.settled) await Promise.resolve().then(() => env.settled(!!(o && o.ok))).catch(() => {});
    }
  }

  async function openJobInner(job, env, fresh) {
    const P = env.player;
    const s0 = await P.state().catch(() => ({ ok: false }));
    if (fresh || !(s0.ok && s0.url && shows(s0.url, job.video_id))) await env.navigate(job.url);
    const s = await waitFor(env, async () => {
      const x = await P.state().catch(() => ({ ok: false }));
      return x.ok && shows(x.url, job.video_id) && x.readyState >= 2 && x.apiReady !== false && x;
    }, 45000, 500);
    if (!s) return { ok: false, why: 'the player did not start (profile, sign-in or "still watching" screen?)' };
    if (!env.streamAlive()) {
      await P.pause().catch(() => {}); // the new episode may already be playing (autoplay): quiet it
      return { ok: false, fatal: true, why: 'the capture ended when the page changed' };
    }
    await P.pause();
    const at = await P.state().catch(() => null);
    return { ok: true, was: at && at.ok && typeof at.t === 'number' ? { t: at.t } : null };
  }

  // Put the episode back where it was when Ukai's window opened it (the learner's point, which Netflix resumed at), so
  // *Continue watching* is not left at the last recorded line: seek, play a moment so the site saves it, pause.
  // Best effort: never throws, and a Stop does not skip it.
  async function goBack(env, was, job) {
    if (!was) return false;
    const P = env.player;
    const env2 = Object.assign({}, env, { shouldStop: () => false });
    try {
      // the site moved on to another video meanwhile: never its point set to this episode's
      if (job && !onJob(await P.state().catch(() => null), job)) return false;
      await P.pause();
      await P.seek(was.t);
      await waitFor(env2, async () => {
        const x = await P.state().catch(() => ({ ok: false }));
        return x.ok && !x.seeking && Math.abs(x.t - was.t) <= 3 && x;
      }, 15000);
      await P.play();
      await env.sleep(2000);
      await P.pause();
      return true;
    } catch (e) {
      return false;
    }
  }

  // jobs in the order to walk, in the tab recorded (his, or Ukai's own window's). -> {status, results:[{job, status, recorded, failed}], message?}
  async function runBatch(jobs, env) {
    return runJobs(jobs, env);
  }

  // An episode that would not open, counted across runs, once the run got to its end: only when another episode opened
  // in it (or it was the only one), as a screen that stops every episode (Netflix's profile, sign-in or household
  // page) is not the episodes' fault. The OPEN_TRIES-th time (removed from the site, another region): `done` with every
  // line failed, so it is not tried for good.
  async function closeUnopened(jobs, results, unopened, openedAny, env) {
    if (!env.api.openFailed || !(openedAny || jobs.length === 1)) return;
    for (const k of unopened) {
      const job = jobs.find((x) => x.job === results[k].job);
      const tries = await Promise.resolve().then(() => env.api.openFailed(job)).catch(() => 0);
      if (tries < OPEN_TRIES) continue;
      const failed = job.lines.map((l) => ({ n: l.n, why: CANT_OPEN }));
      if (!(await postDoneSafe(env, job, failed))) continue;
      if (env.api.opened) await Promise.resolve().then(() => env.api.opened(job)).catch(() => {});
      results[k] = { job: job.job, status: 'done', recorded: 0, failed };
    }
  }

  async function runJobs(jobs, env) {
    const results = [];
    const unopened = [];
    let openedAny = false;
    for (let j = 0; j < jobs.length; j++) {
      const job = jobs[j];
      const prog = { jobIndex: j + 1, jobs: jobs.length, title: job.title };
      if (env.shouldStop()) return { status: 'stopped', results };
      if (j > 0 && !env.streamAlive()) return { status: 'ended', results }; // not 45 s of waiting and a failed post per episode
      env.onProgress(Object.assign({}, prog, { line: 0, lines: job.lines.length, recorded: 0, failed: 0, opening: true }));
      let o;
      say(env, 'open', { job: job.job, video: job.video_id, lines: job.lines.length });
      try { o = await openJob(job, env); } catch (e) { if (e === STOP) return { status: 'stopped', results }; throw e; }
      say(env, o.ok ? 'opened' : 'open-failed', o.ok ? { job: job.job } : { job: job.job, why: o.why });
      if (!o.ok) {
        if (o.fatal) return { status: 'needs-click', results, message: `${o.why}. Press Record now again to go on with "${job.title}".` };
        // the episode would not open (a profile or "still watching" screen, a slow player): its lines stay waiting for
        // the next run, never reported failed; the next episode may open (counted at the end: closeUnopened)
        results.push({ job: job.job, status: 'stuck', recorded: 0, failed: [], left: job.lines.length, why: o.why });
        unopened.push(results.length - 1);
        continue;
      }
      openedAny = true;
      if (env.api.opened) await Promise.resolve().then(() => env.api.opened(job)).catch(() => {});
      const r = await walkJob(job, env, prog);
      if (r.status !== 'ended') await goBack(env, o.was, job);
      say(env, 'job-end', { job: job.job, status: r.status, recorded: r.recorded, failed: r.failed.length, left: r.left || 0, why: r.why });
      results.push(Object.assign({ job: job.job, status: r.status, recorded: r.recorded, failed: r.failed }, r.left ? { left: r.left } : {},
        r.closed ? { closed: r.closed } : {}, r.status === 'stuck' && r.why ? { why: r.why } : {}));
      if (r.status === 'stuck') continue; // its lines wait at Surasura; the next episode may play
      if (r.status !== 'done') return { status: r.status, results };
    }
    await closeUnopened(jobs, results, unopened, openedAny, env);
    return { status: 'done', results };
  }

  const api = { walkJob, openJob, runBatch, goBack, STOP, ABORT, OPEN_TRIES, CANT_OPEN };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.SurasuraWalk = api;
})(typeof self !== 'undefined' ? self : globalThis);
