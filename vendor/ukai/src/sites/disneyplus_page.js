// Disney+, PAGE world: the <video> element accepts currentTime / play / pause directly (public knowledge; not
// verified on a live account). Anything Disney+ needs beyond that belongs here.
(() => {
  // the console switch, inside this closure: a page can neither read nor set it. tools/pack.js writes false here in
  // the store zip.
  const DEBUG = false;
  const video = () => {
    const vs = Array.from(document.querySelectorAll('video'));
    return vs.sort((a, b) => b.videoWidth * b.videoHeight - a.videoWidth * a.videoHeight)[0];
  };
  window.__surasuraPlayer = {
    seek(t) { const v = video(); if (!v) throw new Error('disney+: no video element'); v.currentTime = t; },
    play() { const v = video(); if (v) return v.play(); },
    pause() { const v = video(); if (v) v.pause(); },
    blocker() { return null; },
  };
  DEBUG && console.log('[surasura] disneyplus page player ready');
})();
