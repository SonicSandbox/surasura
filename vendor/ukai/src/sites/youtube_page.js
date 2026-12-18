// YouTube watch pages, in the page's own world (MAIN): the player's own data for the video on the page (no request of
// Ukai's), summed up for the audio rule (src/yt_auto.js) and handed to Ukai's content script (src/yt_watch.js) by a
// window message. YouTube swaps videos without a new page: read again at each of its own navigations and player
// updates, until the player's data is this video's.
(function () {
  // Ukai's two functions, taken before any of YouTube's own scripts run (document_start), and the name gone from the
  // page: the page never sees or changes them
  const { summary, audioOf } = self.UkaiYtAuto;
  try { delete self.UkaiYtAuto; } catch (e) { /* kept: frozen, and only read here */ }
  const idOf = () => {
    try {
      const u = new URL(location.href);
      return u.pathname === '/watch' ? u.searchParams.get('v') : null;
    } catch (e) { return null; }
  };
  let told = null; // the video already told for this page

  function look() {
    const id = idOf();
    if (!id || id === told) return true;
    let s = null;
    try {
      const p = document.getElementById('movie_player');
      if (p && typeof p.getPlayerResponse === 'function') s = summary(p.getPlayerResponse(), id);
      if (!s) s = summary(self.ytInitialPlayerResponse, id); // the first page's data, before the player has its own
    } catch (e) { s = null; }
    if (!s) return false;
    told = id;
    window.postMessage({ ukai: 'yt-page', video: id, audio: audioOf(s) }, location.origin);
    return true;
  }

  // a few tries, half a second apart: the player takes a moment to hold the new video's data
  let timer = null;
  function soon() {
    clearTimeout(timer);
    let n = 0;
    const again = () => { if (!look() && ++n < 20) timer = setTimeout(again, 500); };
    again();
  }
  document.addEventListener('yt-navigate-finish', soon);
  document.addEventListener('yt-player-updated', soon);
  document.addEventListener('DOMContentLoaded', soon);
})();
