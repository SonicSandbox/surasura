// YouTube watch pages, in Ukai's own world: the video on the page, from the page's own data (src/sites/youtube_page.js)
// -> `ytOpened` to the background, for a Japanese one only (Add YouTube videos I open). For a Japanese video, the seconds
// it plays (no ad, not paused, heard: src/watch_log.js meter) -> `watched` when the tab hides and once when he leaves it
// (another video, a page with no video and no miniplayer, the page gone): the background's watch report
// (src/yt_auto.js sweep) and the watch-time log (src/watch_log.js). Measured from the video's own events and the page's:
// no timer, no interval, nothing per frame, no word while he watches. Nothing is put on YouTube's page.
(function () {
  const L = self.UkaiWatchLog;
  const idOf = () => {
    try {
      const u = new URL(location.href);
      const v = u.pathname === '/watch' ? u.searchParams.get('v') : null;
      return v && /^[\w-]{11}$/.test(v) ? v : null;
    } catch (e) { return null; }
  };
  // YouTube's miniplayer: the video plays on in a corner while he browses (the address is no longer the video's)
  const mini = () => !!document.querySelector('ytd-app[miniplayer-is-active]');
  // a message to the background; never throws (the extension reloaded: this page is cut off)
  const ask = (m) => { try { return chrome.runtime.sendMessage(m).catch(() => null); } catch (e) { return Promise.resolve(null); } };
  const player = () => document.querySelector('#movie_player video.html5-main-video') || document.querySelector('#movie_player video');
  const adShowing = () => !!document.querySelector('#movie_player.ad-showing');
  const on = (v) => L.counting(v, adShowing());

  // the video this page shows: {video, start, m (its meter), ja (the page's data said Japanese audio), ended, seen}
  let cur = null;

  // what it played, to the background: only for a Japanese video. `done`: he left it (its session ends).
  function hand(done) {
    if (!cur) return;
    const v = player();
    if (!cur.ja && !done) { cur.m.mark(Date.now(), on(v), v); return; } // (not known Japanese yet: its seconds wait)
    const s = cur.m.take(Date.now(), !done && on(v), v);
    if (cur.ja && (s > 0 || done)) {
      ask({ type: 'watched', site: 'youtube', video: cur.video, language: 'ja', start: cur.start, seconds: s, ended: cur.ended, done: !!done });
    }
  }
  // the video the page shows now (the miniplayer keeps the last one); a change ends the last one's session
  function sync() {
    const id = idOf() || (cur && mini() ? cur.video : null);
    if (id === (cur && cur.video)) return;
    hand(true);
    cur = id ? { video: id, start: Date.now(), m: L.meter(), ja: false, ended: false, seen: false, heard: null } : null;
    if (cur) { const v = player(); cur.m.mark(Date.now(), on(v), v); } // (it may be playing already: autoplay)
  }

  window.addEventListener('message', (ev) => {
    const d = ev.data;
    if (ev.source !== window || !d || d.ukai !== 'yt-page') return;
    sync();
    if (!cur || d.video !== cur.video || cur.ja || d.audio !== 'ja') return; // only this video, once, a Japanese one
    cur.ja = true;
    const video = cur.video;
    afterAd(() => { if (cur && cur.video === video) ask({ type: 'ytOpened', video, audio: 'ja' }); });
  });

  // An ad playing: the add waits for it to end (UKAI-CAPTIONS: its captions are asked of the player, which is on the
  // ad's video meanwhile) — heard on the main video's own events once the ad's class is gone (`media`: no timer, no
  // observer); left with the video (`fn` then finds another video on the page and does nothing)
  let afterAdFn = null;
  function afterAd(fn) {
    if (!adShowing()) { fn(); return; }
    afterAdFn = fn;
  }

  // the main video's own events: each closes the span so far and opens the next if it still counts
  function media(ev) {
    const t = ev.target;
    if (ev.type === 'volumechange' && cur && t && (!t.muted && t.volume > 0) === cur.heard) return; // (a slider's drag)
    const v = player();
    if (!v || ev.target !== v) return; // (a preview elsewhere on the page)
    sync();
    if (!cur) return;
    cur.heard = !v.muted && v.volume > 0;
    const ad = adShowing();
    if (!ad && afterAdFn) { const fn = afterAdFn; afterAdFn = null; fn(); } // (the ad over: the add waiting for it)
    if (ev.type === 'playing' && !ad) cur.seen = true;
    // its end: only once this video has played here (the player may still say "ended" from the last one a moment)
    if (ev.type === 'ended' && !ad && cur.seen) cur.ended = true;
    cur.m.mark(Date.now(), on(v), v);
  }
  for (const name of L.EVENTS) document.addEventListener(name, media, true); // (media events don't bubble: caught on the way down)
  document.addEventListener('yt-navigate-finish', sync);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') hand(false); });
  window.addEventListener('pagehide', () => { hand(true); cur = null; });
  sync();

  // ▶ Study this now (CONTRACT.md v10): Ukai's popup on this tab pauses the video while its words open (never another
  // page's ask)
  try {
    chrome.runtime.onMessage.addListener((m, sender, reply) => {
      if (!m || m.type !== 'ytPause' || (sender && sender.tab)) return false;
      const v = player();
      if (v) v.pause();
      reply({ ok: !!v });
      return false;
    });
  } catch (e) { /* Ukai reloaded: this page is cut off */ }
})();
