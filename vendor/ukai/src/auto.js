// Record by itself (an option, off by default): when Surasura has episodes waiting for clips, Ukai opens its own window
// on the first one and asks for the one press Chrome needs (the icon, or the shortcut); that press records every
// waiting episode. Never while a Netflix / Disney+ player is open in one of the learner's tabs, and never again soon
// after the learner closed or ignored the window. Pure logic over an `env` (fakeable in tests); src/background.js
// supplies the real one.
//
// env = {
//   now() -> ms,
//   get(key), set(key, value), remove(key)   // 'autoRecord' (the option), 'surasuraAuto' (Surasura's say, hello's
//                                            // auto_record), 'autoBackoff' {misses, nextAt}, 'auto' (the window)
//   token() -> string|null, jobs(token) -> {status, jobs}
//   players() -> [tab]       // the learner's tabs holding a player (Ukai's own excluded)
//   busy() -> bool           // a batch or season walk runs, or one of Ukai's own windows is open
//   running() -> bool        // the offscreen recorder says a run is on
//   open(url) -> {tabId, windowId} | {error}, notice(tabId, jobs), stop(), exists(windowId) -> bool,
//   close(tabId, windowId)   // Ukai's tab (the whole window when nothing else is in it)
//   result() -> the last finished run's result, or null
//   locked(fn) -> fn's result, run while nothing else changes 'auto' (src/background.js: windowGone, giveWay and
//                 pressed run under the same lock). Surasura is asked outside it: a slow answer holds nothing up.
// }
// 'auto' = {tabId, windowId, job, opened, started, forPlayer?}: the window Ukai opened by itself (session storage).
(function (root) {
  const MIN = 60 * 1000;
  const IGNORED_AFTER = 10 * MIN; // a window nobody pressed is closed after this long
  const AFTER_RUN = 10 * MIN; // after a finished run: Surasura makes the cards; new picks can wait this long
  const BACKOFF = [30 * MIN, 2 * 60 * MIN, 8 * 60 * MIN]; // after the 1st, 2nd, 3rd+ window closed, ignored or cut short

  // the option as it holds: Surasura's say when it gives one (hello's auto_record true / false), else Ukai's own tick
  const on = (local, surasura) => (typeof surasura === 'boolean' ? surasura : !!local);

  const backoffMs = (misses) => BACKOFF[Math.min(Math.max(misses, 1), BACKOFF.length) - 1];

  async function miss(env) {
    const b = (await env.get('autoBackoff')) || { misses: 0 };
    const next = { misses: b.misses + 1, nextAt: env.now() + backoffMs(b.misses + 1) };
    await env.set('autoBackoff', next);
    return next;
  }

  // One look (the alarm each minute, a tab that became a player). -> what it did, for the log and the tests:
  // 'off' | 'later' | 'busy' | 'player' | 'none' | 'opened' | 'refused' | 'waiting' | 'running' | 'closed-for-player' |
  // 'stopped-for-player' | 'closed-ignored' | 'gone' | 'ended'
  async function tick(env) {
    const first = await env.locked(() => look(env));
    if (first !== 'ask') return first;
    const j = await env.jobs(await env.token());
    if (j.status !== 'ok' || !j.jobs.length) return 'none';
    return env.locked(() => openFor(env, j.jobs));
  }

  // the window there is, or whether Surasura is worth asking -> a result, or 'ask'
  async function look(env) {
    const w = await env.get('auto');
    if (w && !(await env.exists(w.windowId))) { await windowGone(env, w.windowId, await env.result()); return 'gone'; } // a close not heard
    if (w && w.started && !(await env.running())) {
      // the run is over (or its recorder is gone) but its window stayed: never 'running' for good, it goes as at a run's end
      await windowGone(env, w.windowId, await env.result());
      await env.close(w.tabId, w.windowId);
      return 'ended';
    }
    if (w) {
      // his watching comes first: a window that waits is closed, a run is stopped (its lines stay waiting). Not a
      // miss: he did not turn it down, and no window comes while he watches anyway.
      if ((await env.players()).length) {
        if (w.started) {
          await env.set('auto', Object.assign({}, w, { forPlayer: true }));
          await env.stop();
          return 'stopped-for-player';
        }
        await env.remove('auto');
        await env.close(w.tabId, w.windowId);
        return 'closed-for-player';
      }
      if (w.started) return 'running';
      if (env.now() - w.opened > IGNORED_AFTER) {
        await windowGone(env, w.windowId, null);
        await env.close(w.tabId, w.windowId);
        return 'closed-ignored';
      }
      return 'waiting';
    }
    if (!on(await env.get('autoRecord'), await env.get('surasuraAuto'))) return 'off';
    const b = await env.get('autoBackoff');
    if (b && env.now() < b.nextAt) return 'later';
    const token = await env.token();
    if (!token) return 'off'; // not paired: nothing to ask Surasura
    if (await env.busy()) return 'busy';
    if ((await env.players()).length) return 'player';
    return 'ask';
  }

  // Surasura answered: open on the first job, unless things changed meanwhile
  async function openFor(env, jobs) {
    if (await env.get('auto')) return 'waiting'; // another look opened one meanwhile
    // both checks again: asking Surasura took a moment, and he may have pressed play or Record now meanwhile
    if (await env.busy()) return 'busy';
    if ((await env.players()).length) return 'player';
    const job = jobs[0];
    const o = await env.open(job.url);
    if (!o || o.error) { await miss(env); return 'refused'; } // not one of Ukai's sites: never opened, not asked each minute
    await env.set('auto', { tabId: o.tabId, windowId: o.windowId, job: job.job, opened: env.now(), started: false });
    await env.notice(o.tabId, jobs);
    return 'opened';
  }

  // Ukai's window was closed (by him, by Ukai, or at the end of a run). `result`: the run's, when it finished.
  // A run that recorded every episode resets the back-off; a run stopped for his player leaves it; anything else is a miss.
  async function windowGone(env, windowId, result) {
    const w = await env.get('auto');
    if (!w || w.windowId !== windowId) return null;
    await env.remove('auto');
    if (w.forPlayer) return (await env.get('autoBackoff')) || { misses: 0, nextAt: 0 };
    // a run that left an episode's lines waiting (its player would not play) is not a clean run: a miss, so a broken
    // episode is not opened again every 10 minutes
    if (w.started && result && result.status === 'done' && !(result.results || []).some((x) => x.status === 'stuck')) {
      const next = { misses: 0, nextAt: env.now() + AFTER_RUN };
      await env.set('autoBackoff', next);
      return next;
    }
    return miss(env);
  }

  // Record now or the season walk takes over: a window still waiting for the press goes, without counting a miss
  // (two of Ukai's windows would be two players on one account). -> the window's {tabId, windowId}, or null
  async function giveWay(env) {
    const w = await env.get('auto');
    if (!w || w.started) return null;
    await env.remove('auto');
    return { tabId: w.tabId, windowId: w.windowId };
  }

  // the press in the window Ukai opened (startBatch answered ok): the run is on. False when that window is gone.
  async function pressed(env, tabId) {
    const w = await env.get('auto');
    if (!w || w.tabId !== tabId) return false;
    await env.set('auto', Object.assign({}, w, { started: true }));
    return true;
  }

  // the jobs in the order to record: the one the window opened on first, then the rest as Surasura lists them
  function order(jobs, first) {
    const f = jobs.find((x) => x.job === first);
    return f ? [f].concat(jobs.filter((x) => x !== f)) : jobs.slice();
  }

  // the words on the page of Ukai's window while it waits for the click: only what to click
  function noticeText() {
    return '鵜 Click the Ukai icon in this window\'s toolbar ↗ to record';
  }

  const api = { tick, windowGone, giveWay, pressed, order, noticeText, on, backoffMs, IGNORED_AFTER, AFTER_RUN };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.SurasuraAuto = api;
})(typeof self !== 'undefined' ? self : globalThis);
