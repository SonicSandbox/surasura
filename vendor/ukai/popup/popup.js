const $ = (id) => document.getElementById(id);
const D = self.SurasuraDelivery;
let tab, st, meta, mining;

const Q = self.UkaiHint;
// [words, class, the ? line]
const WORDS = {
  added: ['✓ Added to Surasura', 'ok'],
  exists: ['✓ Already in Surasura', 'ok'],
  offline: ['⏳ Surasura isn\'t running: kept here', 'bad', 'Sent by itself when Surasura starts.'],
  busy: ['⏳ Surasura is busy: kept here', 'bad', 'Sent again by itself in a moment.'],
  badtoken: ['🔗 Not connected: press Connect above', 'bad', 'Kept here until Ukai is connected.'],
};

// false once the extension is reloaded or removed under an open popup (its calls would throw "context invalidated")
const alive = () => { try { return !!(chrome.runtime && chrome.runtime.id); } catch (e) { return false; } };

// A message to Ukai's background, given up after `ms`: a background that failed to load answers nothing at all, and a
// button waiting on it would stay pressed for good. -> its answer, or a rejection with words to show.
const RELOAD = 'If this stays, open chrome://extensions, press Reload on Ukai\'s card, and look at its Errors button.';
function toBackground(msg, ms) {
  return D.bounded(chrome.runtime.sendMessage(msg), ms, `Ukai's background did not answer in ${Math.round(ms / 1000)} s`);
}
const bgWhy = (e) => String((e && e.message) || e) + '. ' + RELOAD;

// the message under the form: short words, the details behind a ?
let titleWarn = false; // the message is the form's "check the title" (nothing to check once the send's parts go)
function say(text, cls, hint) {
  titleWarn = false;
  const m = $('msg');
  m.hidden = false;
  m.className = cls || '';
  m.replaceChildren(Q.line(text, hint));
}

// The episode line (CONTRACT.md v4): Surasura's own figures for this tab's video, one line, its words behind the ?;
// "Not in Surasura" when it isn't there (its Send is the box's own button below: one place for it). Nothing while
// Surasura doesn't answer, isn't connected, or is too old for it. Asked through the background: the same figures as
// the icon's mark. `statsHeard(stats or null)`: the box below hears it — its Send goes once the video is in Surasura.
let statsAgain = null; // while Surasura is still bringing the video in or counting it: the line asks again
let statsHeard = () => {};
// The score before Send (CONTRACT.md v10, popup/score.js): `scoreLine(stats)` draws the line for a video not in Surasura
// in place of "Not in Surasura" (null where no score can be: no video, no subtitles yet); `scoreNow` the score running;
// `studyMake()` ▶ Study this now for the line of a video in Surasura whose figures say it can open.
let scoreLine = null, scoreNow = null, studyMake = null, studyIn = null;
let pendingSince = null; // when the line first said Surasura is still bringing it in or counting it (its re-asks' pace)
let statsAsk = 0; // only the latest ask's answer is drawn (a slow one never undoes a newer)
// W5: after a YouTube Send, the line comes back by itself (Surasura's own `pending` line, then its %): until the run
// has claimed the link, the line stays away (never "Not in Surasura" nor a score meanwhile) and asks again, a few times
let sentAsks = 0;
const SENT_MS = 1000, SENT_TRIES = 20;
async function showStats() {
  if (statsAgain !== null) { clearTimeout(statsAgain); statsAgain = null; }
  const box = $('stats');
  const mine = ++statsAsk;
  let r = null;
  try { r = await toBackground({ type: 'stats', tabId: tab.id, url: tab.url, fresh: true }, 8000); } catch (e) { /* nothing shown */ }
  if (mine !== statsAsk) return;
  const since = pendingSince;
  pendingSince = null; // (kept below only while the line still says pending: any other answer starts the pace again)
  if (!r || r.status !== 'ok') {
    statsHeard(null);
    // Surasura not running, where a score would be: said, so the line's absence isn't a mystery (no ▶)
    if (r && r.status === 'offline' && scoreLine) {
      drawScoreLine(box, self.UkaiStats.scoreParts({ status: 'offline' }, {}), null);
      statsAgain = setTimeout(function scoreAgain() { if (alive()) showStats(); }, self.UkaiStats.AGAIN_MS); // (W14: started meanwhile)
    } else box.hidden = true;
    return;
  }
  const s = r.stats;
  if (sentAsks > 0 && !s.in_library && !s.removed) {
    box.hidden = true;
    if (--sentAsks > 0) statsAgain = setTimeout(() => { if (alive()) showStats(); }, SENT_MS);
    return;
  }
  sentAsks = 0;
  statsHeard(s);
  const p = document.createElement('p');
  p.className = 'line';
  let fold = null;
  if (!s.in_library && !s.removed && scoreLine) return scoreLine(s); // (it draws the box)
  if (scoreNow) scoreNow.stop(); // in Surasura now (sent meanwhile): its own line is the figure
  if (!s.in_library && !s.removed) {
    p.className = 'line muted';
    p.append(Object.assign(document.createElement('span'), { textContent: 'Not in Surasura' }));
  } else {
    const P = self.UkaiStats.parts(s);
    // in his Removed: its figures still (a real watch brings it back, Surasura's rule), said first (PROVISIONAL words)
    const ok = P.removed ? Object.assign(document.createElement('span'), { className: 'removed', textContent: 'Removed' })
      : Object.assign(document.createElement('span'), { className: 'ok', textContent: '✓' });
    ok.dataset.hint = P.where; // (W8: its tier; ANTICIPATE e: its % when it came in, when that moved)
    const words = document.createElement('span'); // (one item of the line's flex row: its spaces kept)
    if (P.bare) {
      words.append(ok, (P.removed ? '' : ' In Surasura') + (P.pending ? ' · ' + P.pending : P.finished ? ' · ' + self.UkaiStats.TIER.graduated : '') +
        (P.cards ? ' · ' + P.cards : ''));
    }
    else {
      const pct = Object.assign(document.createElement('b'), { className: 'band-' + P.band, textContent: P.pct });
      // *17 new ›*: the press that grows the popup with its words (popup/words.js, UKAI-POPUP)
      fold = P.lists.length ? self.UkaiWords.make(P.lists, P.newBit, P.lang) : null;
      if (fold) words.append(ok, P.removed ? ' · ' : ' ', pct, ` ${P.known} · `, fold.button, P.cards ? ' · ' + P.cards : '');
      else words.append(ok, P.removed ? ' · ' : ' ', pct, ` ${P.known} · ${P.rest}`);
    }
    p.append(words, Q.mark(P.hint));
    if (P.pending) {
      pendingSince = since === null ? Date.now() : since;
      statsAgain = setTimeout(() => { if (alive()) showStats(); }, self.UkaiStats.againIn(Date.now() - pendingSince, s.pending));
    }
  }
  // ▶ Study this now under the line of a video in Surasura (its figures say it can open; an older Surasura never does)
  if (s.study === true && studyMake && !(studyIn && studyIn.gone)) studyIn = studyIn || studyMake();
  box.replaceChildren(p, ...(fold ? [fold.list] : []), ...(s.study === true && studyIn && !studyIn.gone ? [studyIn] : []));
  box.hidden = false;
  // its ✓ line under ▶, once known (a later ask's redraw has replaced this one: nothing added to it)
  finishLine().then((f) => { if (f && mine === statsAsk && alive()) box.appendChild(f); }, () => {});
}

// UKAI-WATCH-FIRST (CONTRACT.md v13): the ✓ line of a YouTube video he opened with ▶ Study this now — its finish to
// come, taken, or waiting for Surasura (kept a week, src/yt_finish.js `stateOf`). None for a video not studied, when
// his setting is off (hello's `watch_first`) or Surasura took it as off, or for a Surasura before 13. Ruled words
// (Sonic, 12-19): a studied video ends ✓ Done, so every line says ✓, never 🏁; 🏁 Finished stays the Finished tier's
// name, for a video that lands there.
const FINISH = {
  studied: ['▶ Studied · finish it → ✓ Done, cards first', 'When you watch it to the end, Surasura marks it ✓ Done and puts its cards first in Anki.'],
  done: ['✓ Done · cards first', 'Its cards go first in Anki. Undo in Surasura.'],
  waiting: ['⏳ ✓ Done · waiting for Surasura', 'Surasura does it when it opens (kept a week).'],
};
async function finishLine() {
  const url = self.SurasuraYoutube.parse(tab.url).video;
  if (!url) return null;
  const got = await toBackground({ type: 'ytFinishState', video: new URL(url).searchParams.get('v') }, 3000).catch(() => null);
  const w = got && FINISH[got.state];
  if (!w) return null;
  // the setting as Surasura says it now; Surasura closed: the line as recorded (a waiting finish is said all the same)
  const hi = await D.hello(fetch).catch(() => null);
  if (hi && (!(hi.contract >= 13) || hi.watch_first === false)) return null;
  return Q.line(w[0], w[1], 'finish');
}

// ✓ Known on a word of the *N new ›* list (ANTICIPATE a, CONTRACT.md v12): only with a Surasura that takes it
function initMarks() {
  const token = async () => (await chrome.storage.local.get('token').catch(() => ({}))).token || null;
  const call = async (fn) => {
    const t = await token();
    if (!t) { self.ukaiPair.need(); return { status: 'badtoken' }; }
    const r = await fn(t);
    if (r.status === 'badtoken') self.ukaiPair.need();
    return r;
  };
  self.UkaiWords.marker = {
    ready: token().then((t) => (t ? D.hello(fetch) : null)).then((hi) => !!hi && hi.contract >= 12, () => false),
    mark: (lang, word) => call((t) => D.markWord(t, lang, word, fetch)),
    undo: (lang, id) => call((t) => D.undoMark(t, lang, id, fetch)),
  };
}

async function init() {
  $('opts').onclick = () => chrome.runtime.openOptionsPage();
  [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  initMarks();
  self.ukaiPair = initPair();
  (async function queueLoop() { // the queue's line follows the background while the popup is open
    if (!alive()) return; // the extension was reloaded under this popup: nothing left to ask
    try {
      let s = null, why = null;
      try { s = await toBackground({ type: 'status' }, 20000); } catch (e) { why = e; }
      // the background not answering is said, never left as a popup where nothing reacts
      $('queue').className = why ? 'bad' : 'muted';
      $('queue').replaceChildren(...(why ? [Q.line('⚠ Ukai\'s background isn\'t answering', bgWhy(why))]
        : s && s.queued ? [Q.line(`⏳ ${s.queued} subtitle${s.queued === 1 ? '' : 's'} wait for Surasura`, 'Sent by itself when Surasura answers.')] : []));
    } catch (e) { /* the next look tries again */ }
    setTimeout(queueLoop, 2000);
  })();
  if (await initYoutube()) return;
  try {
    st = await chrome.tabs.sendMessage(tab.id, { type: 'getState' });
  } catch (e) {
    st = null;
  }
  mining = await initMining(tab, st);
  const none = (text, hint) => {
    $('none').hidden = false;
    $('none').replaceChildren(Q.line(text, hint, 'muted'));
    showStats(); // (not awaited: nothing here waits on Surasura's figures)
  };
  if (!st) {
    const onSite = /:\/\/[^/]*(netflix\.com|disneyplus\.com)\//.test(tab.url || '');
    if (!onSite) return none('▶ Open a video', 'YouTube, Netflix or Disney+, with subtitles on.');
    none('↻ Reload this page for Ukai', 'It was open before Ukai was installed or reloaded, so Ukai can\'t read it yet. ' +
      'After the reload, start the video with subtitles on, then open Ukai again.');
    const b = document.createElement('button');
    b.textContent = 'Reload this page';
    b.onclick = () => { chrome.tabs.reload(tab.id); window.close(); };
    $('none').appendChild(b);
    return;
  }
  if (!st.videoId) return none('▶ Open an episode and start it');
  if (!st.tracks.length) {
    return none('💬 No subtitles seen yet', 'Turn subtitles on in the player, in the language you study, and let it play a few seconds. ' +
      'Turned them on before installing Ukai? Reload the page.');
  }
  $('found').hidden = false;
  // in Surasura already: the send's parts go (nothing to send), the season walk stays (its other episodes may not be)
  let inLib = false;
  const fit = () => {
    $('sendParts').hidden = inLib;
    $('found').hidden = inLib && $('seasonBtn').hidden;
    if (inLib && titleWarn) $('msg').hidden = true;
  };
  statsHeard = (s) => { inLib = !!(s && s.in_library); fit(); };
  const v = self.UkaiStats.videoOf(tab.url || '');
  if (v) {
    // the score of the chosen track, scored again when another is picked (Surasura keeps each); ▶ beside Send
    const study = makeStudy({ tab, site: v.site, id: v.id, say, open: alive });
    study.hidden = true;
    $('sendParts').appendChild(study);
    studyMake = () => makeStudy({ tab, site: v.site, id: v.id, say, open: alive });
    let scoredFor = null, lastS = null;
    scoreLine = (s) => {
      lastS = s;
      const key = s.language + '|' + $('track').value;
      if (scoreNow && scoredFor === key) return scoreNow.redraw();
      if (scoreNow) scoreNow.stop();
      scoredFor = key;
      scoreNow = makeScore({ box: $('stats'), tab, site: v.site, id: v.id, language: s.language, open: alive,
        title: () => $('title').value || st.docTitle || '', text: trackText,
        study: (on) => { study.hidden = !on || !!study.gone; } });
      scoreNow.run();
    };
    $('track').onchange = () => { if (lastS && !inLib) scoreLine(lastS); };
  }
  showStats();
  // his episode: sending it comes first; the mining box (episodes waiting, the last run) goes under the form
  if (!(mining && mining.own)) $('main').after($('mining'));
  for (const t of st.tracks) {
    const o = document.createElement('option');
    o.value = t.key;
    o.textContent = `${t.language || 'unknown language'} – ${t.count} cues`;
    $('track').appendChild(o);
  }
  // the player's own data first (numbers for season / episode), the visible text only as a fallback
  const mm = await chrome.tabs.sendMessage(tab.id, { type: 'getMeta' }).catch(() => null);
  meta = (mm && mm.meta) || null;
  const why = mm && mm.error;
  const i = meta && (meta.title || meta.show) ? meta : st.info || {};
  $('title').value = i.title || st.docTitle || '';
  $('show').value = meta && meta.film ? '' : i.show || '';
  $('season').value = i.season ?? '';
  $('episode').value = i.episode ?? '';
  // a check before sending stays in sight; what the player said, behind the ?
  $('detected').replaceChildren(!meta ? Q.line('⚠ Read from the page text: check them', why ? 'The player\'s data: ' + why : '')
    : meta.film ? Q.line('🎞 A film', 'No season or episode.')
    : Q.line('✓ From the player', `${meta.show || '?'} · season ${meta.season ?? '?'} · episode ${meta.episode ?? '?'}`));
  if (meta && meta.episodes && meta.episodes.length > 1 && st.site === 'netflix') {
    $('seasonBtn').hidden = false;
    $('seasonBtn').textContent = `📺 Whole season (${meta.episodes.length}) · β`;
    $('seasonBtn').dataset.hint = `Experimental, one press: this tab collects all ${meta.episodes.length} episodes' subtitles, muted ` +
      `(about ${Math.ceil(meta.episodes.length * 25 / 60)} min), then comes back here. Leave it open and don't click in it; ` +
      'other tabs and windows are fine.';
    $('seasonBtn').onclick = () => startSeason(meta);
    fit();
  }
  if (!i.title && !inLib) {
    say('⚠ No title from the player yet: check it', '', 'Move the mouse over the video and the player shows it.');
    titleWarn = true;
  }
  $('send').onclick = send;
}

// The chosen track's cues, for the score: only a track in the open library's language (`lang`)
async function trackText(lang) {
  const track = st.tracks.find((t) => t.key === $('track').value);
  if (!track || track.language !== lang) return { status: 'notrack' };
  const r = await chrome.tabs.sendMessage(tab.id, { type: 'getCues', key: track.key }).catch(() => null);
  const cues = r && Array.isArray(r.cues) ? r.cues : [];
  if (!cues.length) return { status: 'notrack' };
  // (`partial`: Ukai can't tell yet whether a Disney+ track is still filling; it sends what Send would send)
  return { cues, asr: false, partial: false, source: 'page', rung: null };
}

async function send() {
  $('send').disabled = true;
  try {
    const track = st.tracks.find((t) => t.key === $('track').value);
    const { cues } = await chrome.tabs.sendMessage(tab.id, { type: 'getCues', key: track.key });
    // artwork only when Surasura's hello says its cover download is on (offline: none, a late cover is not worth a fetch)
    const hi = await D.hello(fetch);
    const cv = hi && hi.covers === true
      ? await chrome.tabs.sendMessage(tab.id, { type: 'getCover' }).catch(() => null)
      : { cover: null, why: hi ? 'Surasura\'s cover download is off' : 'Surasura did not answer' };
    const payload = D.buildPayload(st, track, cues, {
      title: $('title').value, show: $('show').value, season: $('season').value, episode: $('episode').value,
    }, cv && cv.cover);
    // Surasura may take a while on a long subtitle; a minute with no answer at all is said, and the button comes back.
    // Not "reload": the send may still land (the line below says so when the background itself is gone).
    let r;
    try { r = await toBackground({ type: 'send', payload }, 60000); } catch (e) {
      say('⏳ No answer in a minute', 'bad', 'It may still arrive: look in Surasura\'s library before sending again. (' + ((e && e.message) || e) + ')');
      $('send').disabled = false;
      return;
    }
    if (r.status === 'rejected') say('✗ Surasura didn\'t take it', 'bad', r.why);
    else if (r.status === 'error') say('✗ Something went wrong', 'bad', r.why);
    else if (r.status === 'badtoken' && !r.queueFull) {
      self.ukaiPair.need();
      say(...WORDS.badtoken);
    } else if (r.queueFull) {
      // never only behind a ?: this subtitle is lost unless sent again
      say('✗ NOT kept: Ukai\'s waiting list is full. Start Surasura, then send again', 'bad');
    } else {
      if (r.status === 'added' || r.status === 'exists') showStats(); // ✓ now, its figures as Surasura has them
      const [said, cls, hint] = WORDS[r.status];
      // W10: where it went, named as Surasura's window names it (`✓ Added · 🆕 New arrivals`)
      const t = self.UkaiStats.tierName(r.tier);
      const text = !t ? said : r.status === 'added' ? '✓ Added · ' + t : '✓ In Surasura · ' + t;
      say(text, cls, (hint ? hint + '\n' : '') + `${payload.title} · ${payload.language} · ${cues.length} cues · ` +
        (payload.cover ? 'cover sent' : 'no cover: ' + ((cv && cv.why) || 'unknown')));
    }
  } catch (e) {
    say('✗ Something went wrong', 'bad', String(e));
  }
  $('send').disabled = false;
}

// An older Ukai still running than its folder holds (UKAI-STALE; src/build.js): this page is read from the folder, the
// worker isn't — reloaded once for that build (the popup closes with it; never under a run), else the popup as always
(self.UkaiBuild ? self.UkaiBuild.check({
  loaded: () => chrome.runtime.getManifest().version,
  disk: async () => (await (await fetch(chrome.runtime.getURL('manifest.json'), { cache: 'no-store' })).json()).version,
  said: async () => (await chrome.storage.local.get('surasuraBuild')).surasuraBuild || null,
  unpacked: async () => (await chrome.management.getSelf()).installType === 'development',
  busy: () => self.UkaiBuild.running(chrome),
  get: async (k) => (await chrome.storage.local.get(k))[k],
  set: (k, v) => chrome.storage.local.set({ [k]: v }),
  reload: () => chrome.runtime.reload(),
  now: () => Date.now(),
}) : Promise.resolve('same')).catch(() => 'same').then((did) => { if (did !== 'reloaded') init(); });

async function startSeason(m) {
  // one press: the walk runs in this tab at once (opening the popup here is Chrome's leave to hold its capture), and
  // brings it back here after
  const lang = st.tracks.find((t) => t.key === $('track').value).language;
  $('seasonBtn').disabled = true;
  const fail = (why) => { say('✗ Couldn\'t start the season walk', 'bad', why); $('seasonBtn').disabled = false; };
  // Netflix plays one video at a time: a video in another of his tabs would stop the walk's
  const own = Object.keys((await chrome.storage.session.get('own').catch(() => ({}))).own || {}).map(Number);
  const H = self.SurasuraHosts;
  if (H.watchTabs(await chrome.tabs.query({ url: ['*://*.netflix.com/*', '*://*.disneyplus.com/*'] }), own.concat([tab.id])).length) {
    return fail('Netflix plays one video at a time: close the video in your other tab first.');
  }
  let streamId;
  try { streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: tab.id }); } catch (e) { return fail(String((e && e.message) || e)); }
  const { token } = await chrome.storage.local.get('token');
  let r;
  try {
    r = await toBackground({ type: 'startHere', kind: 'season', tabId: tab.id, streamId, token, episodes: m.episodes, language: lang }, 30000);
  } catch (e) { return fail(bgWhy(e)); }
  if (!r || !r.ok) return fail((r && r.why) || 'no answer');
  $('found').hidden = true;
  statsHeard = () => {}; // the walk runs: a later answer of the line never brings the form back
  if (mining) mining.refresh(); // the running line and its Stop
}

// YouTube's wait (v12): one small ⏳ whose tip says it in a few words (Sonic 12-19: never the hold's sentence on screen)
const HOLD_TIP = 'YouTube says wait: in by itself once it ends';
function setHint(el, tip) { el.dataset.hint = tip; el.setAttribute('aria-label', tip); }
function holdMark(tip) {
  const m = Object.assign(document.createElement('span'), { className: 'hold', textContent: '⏳', tabIndex: 0 });
  m.setAttribute('role', 'img');
  if (tip) setHint(m, tip);
  return m;
}

// The Send's line when its page's captions went (UKAI-CAPTIONS, spec §1.6; words PROVISIONAL)
const CAPTION_WORDS = {
  manual: ['✓ Added to Surasura', 'ok', 'From this page\'s captions: nothing downloaded. In New arrivals.'],
  asr: ['✓ Added · 🤖 YouTube\'s captions', 'ok', 'YouTube\'s automatic captions. Surasura hears the video later when it can.'],
  hear: ['✓ Sent · 👂 heard first', 'ok', 'Surasura hears its words before it comes in.'],
};

// YouTube: only hands links to Surasura (POST /v1/youtube); nothing is recorded there. A button shows only when its
// press can do something: paired (else the Connect box above is the one step), Surasura not refusing YouTube for a
// reason other than the risk OK (its words instead), and — for this video's — not in Surasura already, nor just sent.
// A video in his Removed shows ↩ Put back in Send's place (CONTRACT.md v9: Surasura's own Put back, undoable there;
// never downloaded again) when Surasura's line says it takes it (`can_put_back`); it needs no risk OK (nothing runs).
// Surasura's YouTube risk OK not given: its tick shows in place (CONTRACT.md v8, Surasura's own setting and words) with
// the buttons right below it, off until it is ticked (Sonic, 2026-12-17: what the OK is for stays in view); once offered
// it stays for this popup, ticked, so nothing moves.
async function initYoutube() {
  const l = self.SurasuraYoutube.parse(tab.url || '');
  if (!l.video && !l.playlist) return false;
  const box = $('yt');
  let token = (await chrome.storage.local.get('token').catch(() => ({}))).token || null; // unread: as not paired
  let risk = null; // the risk tick as Surasura answered (D.youtubeRisk), or null: not asked / no answer
  let inLib = false;
  let canBack = false; // the video is in his Removed and Surasura takes ↩ Put back for it (its line's `can_put_back`)
  const btn = (text, urls) => {
    const b = document.createElement('button');
    b.textContent = text;
    b.onclick = async () => {
      b.disabled = true;
      const page = b === video ? await pageCaptions() : { caps: null, asked: false }; // (v11: this video's own captions, no download)
      const r = await D.postYoutube(token, urls, fetch, false, page.caps);
      // "any more" only for a token Surasura refused (a 401 writes lostToken first); before any pairing: not yet
      const lost = r.status === 'badtoken' && !!(await chrome.storage.local.get('lostToken')).lostToken;
      const words = {
        // (no explainer for a video whose page had no captions, nor for one kept through YouTube's wait: its ⏳ says it)
        ok: r.from === 'captions' ? (r.hear ? CAPTION_WORDS.hear : r.asr ? CAPTION_WORDS.asr : CAPTION_WORDS.manual)
          : page.asked || r.held ? ['✓ Sent to Surasura', 'ok']
          : ['✓ Sent to Surasura', 'ok', 'It reads the ' + (urls[0].includes('/playlist') ? 'playlist' : 'video') +
          ' in the background; the videos arrive in New arrivals (a playlist can take a few minutes).'],
        // a second press while the first run goes on: Surasura answers 409, shown as `refused`
        refused: ['✗ Surasura said no', 'bad', r.why],
        offline: ['⏳ Surasura isn\'t running', 'bad'],
        busy: ['⏳ Surasura is busy: try again in a moment', 'bad'],
        badtoken: [lost ? '🔗 Surasura doesn\'t know Ukai any more: press Connect' : '🔗 Not connected: press Connect', 'bad'],
        rejected: ['✗ Surasura didn\'t take it', 'bad', r.why],
      }[r.status];
      if (r.status === 'badtoken') self.ukaiPair.need();
      b.disabled = false;
      if (r.status === 'refused' && r.risk) { // its OK taken back meanwhile: the tick, here (its words if it can't be read)
        await readRisk();
        draw();
        if (!tickRow.hidden) return;
      }
      if (r.status === 'ok' && r.in) { b.sent = true; draw(); showStats(); return; } // in already: its episode line
      say(...words);
      if (r.status === 'ok' && r.held) $('msg').children[0].append(holdMark(holdTip())); // kept: in by itself after the wait
      if (r.status === 'ok') { // on its way: never "Not in Surasura" (nor a score) meanwhile; its line comes back (W5)
        if (scoreNow) scoreNow.stop();
        studyOn = false;
        $('stats').hidden = true; b.sent = true; draw();
        if (b === video) { sentAsks = SENT_TRIES; clearTimeout(statsAgain); statsAgain = setTimeout(() => { if (alive()) showStats(); }, SENT_MS); }
      }
    };
    box.appendChild(b);
    return b;
  };
  // Surasura's risk tick, in place: its words and its ? as Surasura's own downloader shows them
  const tick = Object.assign(document.createElement('input'), { type: 'checkbox' });
  const tickWords = document.createElement('span');
  const tickRow = Object.assign(document.createElement('label'), { className: 'check' });
  const whyLine = Object.assign(document.createElement('p'), { className: 'line muted' });
  box.append(tickRow, whyLine);
  // YouTube's wait (v12, the risk read's `hold`): one small ⏳ after the buttons, its tip in a few words — never a sentence
  const hold = holdMark('');
  const holdTip = () => (risk && risk.hold && risk.hold.tip) || HOLD_TIP;
  tick.onchange = async () => {
    tick.disabled = true;
    const r = await D.youtubeRisk(token, fetch, tick.checked).catch(() => ({ status: 'busy' }));
    riskAsk++; // a read sent before this set is older than it
    tick.disabled = false;
    if (r.status === 'ok') {
      risk = r;
      if (r.ticked) chrome.runtime.sendMessage({ type: 'riskTicked' }).catch(() => {}); // refused adds asked again
      if (r.ticked && scoreNow) scoreNow.again(); // the score that waited on the tick (state ③) comes by itself
    } else {
      tick.checked = !tick.checked;
      if (r.status === 'badtoken') self.ukaiPair.need();
      say(...({ offline: ['⏳ Surasura isn\'t running', 'bad'], busy: ['⏳ Surasura is busy: try again in a moment', 'bad'] }[r.status]
        || ['✗ Surasura didn\'t take it', 'bad', r.why]));
      await readRisk(); // the box then shows what Surasura holds (a set that landed late included)
    }
    draw();
  };
  // UKAI-CAPTIONS (CONTRACT.md v11): his Send carries the captions this page already loaded (the score's ask heard them:
  // no second ask), so Surasura writes the transcript with no download; none heard, an older Surasura → the link alone
  // -> {caps, asked}: `asked`, this press read the page for them (a Surasura at 11, the line's language known)
  let lineLanguage = null;
  async function pageCaptions() {
    let v = null;
    try { v = l.video ? new URL(l.video).searchParams.get('v') : null; } catch (e) { v = null; }
    const hi = v && lineLanguage ? await D.hello(fetch).catch(() => null) : null;
    if (!hi || !(hi.contract >= 11)) return { caps: null, asked: false };
    const send = async (m) => { try { return await chrome.tabs.sendMessage(tab.id, m, { frameId: 0 }); } catch (e) { return null; } };
    const got = await self.UkaiYtCaptions.forSend({
      page: async () => ((await send({ type: 'ytPage' })) || {}).page || null,
      heard: async (lang) => ((await send({ type: 'ytHeard', lang })) || {}).heard || null,
    }, v, lineLanguage, {}).catch((e) => ({ none: 'error', log: [String(e)] }));
    try {
      chrome.runtime.sendMessage({ type: 'runLog', src: 'popup', ev: 'yt-captions', data: { video: v,
        got: got.captions ? (got.captions.asr ? 'asr' : 'manual') : got.none, ladder: (got.log || []).join('; ') || undefined } }).catch(() => {});
    } catch (e) { /* reloaded */ }
    return { caps: got.captions || null, asked: true };
  }
  const video = l.video ? btn('Send this video to Surasura', [l.video]) : null;
  const back = l.video ? document.createElement('button') : null;
  if (back) {
    back.textContent = '↩ Put back';
    back.dataset.hint = 'Back from Surasura\'s Removed. Undo in Surasura sends it back.';
    back.onclick = async () => {
      back.disabled = true;
      const r = await D.putBack(token, new URL(l.video).searchParams.get('v'), fetch).catch(() => ({ status: 'busy' }));
      back.disabled = false;
      if (r.status === 'badtoken') self.ukaiPair.need();
      say(...({
        ok: ['↩ Put back in Surasura', 'ok', 'Back where it was before you removed it. Undo in Surasura sends it back.'],
        refused: ['✗ Already out of Removed', 'bad', r.why],
        offline: ['⏳ Surasura isn\'t running', 'bad'],
        busy: ['⏳ Surasura is busy: try again in a moment', 'bad'],
        badtoken: ['🔗 Not connected: press Connect', 'bad'],
        unsupported: ['✗ This Surasura can\'t put it back from here', 'bad', 'Put it back from Removed in Surasura.'],
      }[r.status] || ['✗ Surasura didn\'t take it', 'bad', r.why]));
      if (r.status === 'ok') { $('stats').hidden = true; back.sent = true; draw(); } // on its way back: never "Removed" meanwhile
      else if (r.status === 'refused') showStats(); // what Surasura holds now (put back elsewhere, or purged)
    };
    box.appendChild(back);
  }
  // ▶ Study this now beside Send, once the score says it can open (popup/score.js)
  const vid = l.video ? new URL(l.video).searchParams.get('v') : null;
  let studyOn = false;
  const ytTitle = () => String(tab.title || '').replace(/\s*-\s*YouTube\s*$/, '');
  const study = vid ? makeStudy({ tab, site: 'youtube', id: vid, title: ytTitle(), language: () => lineLanguage, say, open: alive }) : null;
  if (study) box.appendChild(study);
  if (vid) {
    studyMake = () => makeStudy({ tab, site: 'youtube', id: vid, title: ytTitle(), language: () => lineLanguage, say, open: alive });
    scoreLine = (s) => {
      if (scoreNow && scoreNow.language === s.language) return scoreNow.redraw();
      if (scoreNow) scoreNow.stop();
      scoreNow = makeScore({ box: $('stats'), tab, site: 'youtube', id: vid, language: s.language, open: alive,
        title: ytTitle,
        text: (lang, press) => youtubeText(tab, vid, lang, press, alive),
        study: (on) => { studyOn = on; draw(); } });
      scoreNow.language = s.language;
      scoreNow.run();
    };
  }
  const playlist = l.playlist ? btn('Send the whole playlist', [l.playlist]) : null;
  box.appendChild(hold);
  let riskAsk = 0; // only the latest read applies (a set meanwhile makes it older)
  async function readRisk() {
    const mine = ++riskAsk;
    const got = token ? await D.youtubeRisk(token, fetch).catch(() => null) : null;
    if (mine !== riskAsk) return;
    risk = got;
    if (risk && risk.status === 'badtoken') { token = null; self.ukaiPair.need(); }
  }
  let ready = false;
  let tickShown = false; // the tick was offered in this popup: it stays (ticked or not)
  function draw() {
    if (!ready) return;
    const ok = risk && risk.status === 'ok';
    const askTick = !!token && ok && !risk.ticked;
    if (askTick) tickShown = true;
    const showTick = !!token && ok && tickShown;
    const why = token && ((ok && risk.ticked && risk.why) || (risk && risk.status === 'refused' && risk.why)) || null;
    const blocked = !token || !!why;
    if (showTick) {
      tickWords.textContent = risk.words;
      tick.checked = !!risk.ticked;
      tickRow.replaceChildren(tick, tickWords, ...(risk.tip ? [Q.mark(risk.tip)] : []));
    }
    tickRow.hidden = !showTick;
    whyLine.textContent = why || '';
    whyLine.hidden = !why;
    if (video) { video.hidden = blocked || inLib || canBack || !!video.sent; video.disabled = askTick; }
    if (back) back.hidden = !token || !canBack || !!back.sent;
    if (study) study.hidden = !token || !studyOn || !!study.gone || inLib || canBack || !!(video && video.sent);
    if (playlist) { playlist.hidden = blocked || !!playlist.sent; playlist.disabled = askTick; }
    const held = !!token && ok && !!risk.hold;
    if (held) setHint(hold, risk.hold.tip);
    hold.hidden = !held || [video, playlist].every((x) => !x || x.hidden); // (beside a Send; a kept Send's own ⏳ says it after)
    box.hidden = [tickRow, whyLine, video, back, study, playlist].every((x) => !x || x.hidden);
    // the first button shown is the main one (the accent), also when this video's went
    const first = [video, back, playlist].find((b) => b && !b.hidden);
    for (const b of [video, back, playlist]) if (b) b.className = b === first ? 'primary' : '';
  }
  statsHeard = (s) => { inLib = !!(s && s.in_library); canBack = !!(s && s.removed && s.can_put_back === true); lineLanguage = (s && s.language) || null; draw(); };
  chrome.storage.onChanged.addListener((ch) => { // paired meanwhile (the Connect box above), or a 401 took the token
    if (!('token' in ch)) return;
    token = ch.token.newValue || null;
    readRisk().then(draw);
  });
  // drawn once both are known (no button that shows, then goes); a line that fails to draw never holds the buttons back
  await Promise.all([readRisk(), showStats().catch(() => statsHeard(null))]);
  ready = true;
  draw();
  return true;
}
