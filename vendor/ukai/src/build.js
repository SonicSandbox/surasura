// The Ukai this browser runs against the one in its folder (UKAI-STALE, 2026-12-19). Chrome keeps running an unpacked
// extension's worker until the extension is reloaded: on Sonic's laptop (Surasura 3.0.28.1) the files on disk were new
// while the worker still ran the code from before the install, and the manifest still said 0.2.0, so Chrome saw no
// change. Since then each vendoring stamps a higher version (Surasura's scripts/vendor_ukai.py: x.y.z.<commits>) and
// Surasura's hello says it (`ukai_build`, kept as 'surasuraBuild'). When the build running is older than the one its
// folder now holds, Ukai reloads itself (chrome.runtime.reload(): an unpacked extension is read again from its folder)
// — once a build at most, never under a run, and only an unpacked Ukai. Pure logic over an `env` (fakeable in tests;
// src/background.js and popup/popup.js supply the real one).
//
// env = {
//   loaded() -> string           // the version running (chrome.runtime.getManifest().version)
//   disk() -> string|null        // the version the folder holds now (its manifest.json, fetched); null: unreadable
//   said() -> string|null        // the version Surasura put in the folder (hello's `ukai_build`)
//   unpacked() -> bool           // loaded unpacked (chrome.management.getSelf().installType === 'development')
//   busy() -> bool               // a run, a capture or a pairing going on: never reloaded under it (`running`)
//   get(key), set(key, value)    // local storage: 'ukaiReload' {to, from, at} — the one reload asked, by its build
//   reload()
//   now() -> ms
// }
(function (root) {
  const VERSION = /^\d{1,5}(\.\d{1,5}){0,3}$/; // Chrome's: one to four parts, each 0-65535
  const KEY = 'ukaiReload';

  // '0.2.0.431' -> [0, 2, 0, 431]; anything that isn't a version -> null
  function parse(v) {
    if (typeof v !== 'string' || !VERSION.test(v)) return null;
    const parts = v.split('.').map(Number);
    if (parts.some((p) => p > 65535)) return null;
    while (parts.length < 4) parts.push(0);
    return parts;
  }

  // whether version `a` is higher than `b` (either not a version: false)
  function newer(a, b) {
    const x = parse(a), y = parse(b);
    if (!x || !y) return false;
    for (let i = 0; i < 4; i++) if (x[i] !== y[i]) return x[i] > y[i];
    return false;
  }

  // The build a reload would bring, or null. The folder's own manifest decides when it can be read (a Surasura that
  // vendored a newer one while Ukai is loaded from another folder: a reload brings nothing); unreadable, Surasura's say.
  function target(loaded, disk, said) {
    if (!parse(loaded)) return null;
    if (parse(disk)) return newer(disk, loaded) ? disk : null;
    return newer(said, loaded) ? said : null;
  }

  // -> 'same' (nothing newer) | 'elsewhere' (Surasura's is newer, the folder isn't) | 'packed' (not unpacked: the store
  // updates it) | 'busy' | 'tried' (reloaded for this build already: never a loop) | 'reloaded'
  async function check(env) {
    const loaded = await env.loaded();
    const disk = await Promise.resolve().then(() => env.disk()).catch(() => null);
    const said = await Promise.resolve().then(() => env.said()).catch(() => null);
    const to = target(loaded, disk, said);
    if (!to) return newer(said, loaded) ? 'elsewhere' : 'same';
    if (!(await env.unpacked())) return 'packed';
    if (await env.busy()) return 'busy';
    const was = await env.get(KEY);
    if (was && was.to === to) return 'tried';
    await env.set(KEY, { to, from: loaded, at: env.now() });
    await env.reload();
    return 'reloaded';
  }

  // A run going on, from what every page of Ukai can see (the worker adds its in-memory captures and openings): a lent
  // tab not left, a pairing waiting, Ukai's own window still open (a closed one's entry stays in 'own': never pruned),
  // the recorder running. `c` = chrome (or a fake of its storage.session, tabs.get, runtime.sendMessage).
  async function running(c) {
    const s = await c.storage.session.get(['own', 'lent', 'pending']);
    if ((s.lent && !s.lent.left) || s.pending) return true;
    for (const id of Object.keys(s.own || {}).map(Number)) {
      try { await c.tabs.get(id); return true; } catch (e) { /* closed */ }
    }
    const st = await c.runtime.sendMessage({ to: 'offscreen', type: 'status' }).catch(() => null);
    return !!st && st.state === 'running';
  }

  const api = { parse, newer, target, check, running, KEY };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.UkaiBuild = Object.freeze(api);
})(typeof self !== 'undefined' ? self : globalThis);
