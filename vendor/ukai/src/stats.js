// The episode line (CONTRACT.md v4, GET /v1/stats/<site>/<id>): Surasura's own figures for the video a tab is on — its
// % known (in Surasura's colours), its new words, the cards made — for the popup's one line and the % on Ukai's icon.
// Nothing is counted here: every number is the one Surasura's row shows. Nothing is ever put on the site's page.
(function (root) {
  const TTL = 5 * 60 * 1000; // a video's figures are asked again after this long (or at once after a Send)
  const PENDING_TTL = 20 * 1000; // ... a video Surasura is still bringing in or counting: soon (the minute's look)
  const KEPT = 40; // videos whose figures are kept (chrome.storage.session `stats`), the latest asked
  // The popup's line asks again while Surasura still brings the video in or counts it (UKAI-FAST): soon at first — a
  // count takes a second or two once the captions are in (AGAIN_SOON_MS); a transcript still downloading, at the
  // score's own pace (AGAIN_DOWNLOAD_MS, src/delivery.js PENDING_EVERY) — then, past SOON_FOR_MS of waiting, every AGAIN_MS
  const AGAIN_SOON_MS = 1000, AGAIN_DOWNLOAD_MS = 2000, AGAIN_MS = 10000, SOON_FOR_MS = 60000;
  const againIn = (waited, pending) => (waited >= SOON_FOR_MS ? AGAIN_MS
    : pending === 'counting' ? AGAIN_SOON_MS : AGAIN_DOWNLOAD_MS);
  // Surasura's *% known* bands (its app/theme.py STATUS; the rows' plain one is the ink)
  const BAND = { ok: '#7fcf9f', warn: '#e7bf72', plain: '#7d8aa2' };
  const BAND_INK = { ok: '#04060a', warn: '#04060a', plain: '#04060a' };

  // A tab's address -> {site, id} of the video it plays, or null (a browse page, another site). The same ids Surasura's
  // library keeps: Netflix's digits and Disney+'s id as Ukai sends them (src/sites/*.js), YouTube's eleven characters.
  function videoOf(href) {
    let u;
    try { u = new URL(href); } catch (e) { return null; }
    const host = u.hostname.replace(/^(www|m)\./, '');
    let m;
    if (/(^|\.)netflix\.com$/.test(host) && (m = u.pathname.match(/^\/(?:[a-z-]+\/)?watch\/(\d+)/i))) return { site: 'netflix', id: m[1] };
    if (/(^|\.)disneyplus\.com$/.test(host) &&
      (m = u.pathname.match(/^\/(?:[a-z-]+\/)?(?:play|video)\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/i))) {
      return { site: 'disneyplus', id: m[1] };
    }
    let id = null;
    if (host === 'youtu.be') id = u.pathname.slice(1).split('/')[0];
    else if (host === 'youtube.com' && u.pathname === '/watch') id = u.searchParams.get('v');
    else if (host === 'youtube.com' && u.pathname.startsWith('/shorts/')) id = u.pathname.split('/')[2];
    return id && /^[\w-]{11}$/.test(id) ? { site: 'youtube', id } : null;
  }
  const keyOf = (v) => v.site + ':' + v.id;

  const list = (words, more) => words.join(' · ') + (more ? ` · +${more} more` : '');
  // The popup's list behind *N new ›* (UKAI-POPUP): {words: [[word, reading], …], more} — Surasura's `new_list` (every
  // word with the reading its plan keys it by, the line's order; since 3.0.29), else an older one's `new_words`
  // without readings. `a`: the stats answer, or the score's.
  function newList(a) {
    if (Array.isArray(a.new_list)) {
      const words = a.new_list.filter((x) => Array.isArray(x) && typeof x[0] === 'string').map((x) => [x[0], typeof x[1] === 'string' ? x[1] : '']);
      return { words, more: a.new_list_more > 0 ? a.new_list_more : 0 };
    }
    const words = Array.isArray(a.new_words) ? a.new_words.filter((w) => typeof w === 'string').map((w) => [w, '']) : [];
    return { words, more: a.new_more > 0 ? a.new_more : 0 };
  }
  const NEW = '🆕 New', YOUNG = '🌱 Young';
  const LINE = 'Surasura\'s figures for it, as its row shows them.'; // the episode line's ? (PROVISIONAL)

  // Surasura's `pending` (a video on its way in, its figures not counted yet) -> the line's words (PROVISIONAL)
  const PENDING = {
    transcript: ['⏳ getting its transcript', 'Surasura is downloading its transcript. This line fills in once it\'s counted.'],
    counting: ['⏳ counting', 'In New arrivals: Surasura is counting its words. This line fills in once it\'s done.'],
  };
  // Surasura's `pending` when it is one Ukai knows, else null (kept briefly, and said, only then)
  const pendingOf = (s) => (s && typeof s.pending === 'string' && Object.prototype.hasOwnProperty.call(PENDING, s.pending)
    ? PENDING[s.pending] : null);

  // The figures -> the line's parts: {pct, band, rest, newBit, lists, hint}. `pct` "72%" (or "—" with no figure), `rest`
  // the words after it (`newBit` its first, "48 new": the press when `lists` has words). `lists` the words behind the
  // press (UKAI-POPUP): [{head, words: [[word, reading]], more}] — the new words (the episode's most used first) and
  // the young ones (cards still learned), only once its *N new* is counted. `hint` the ?'s one line; while nothing is
  // counted it says why (and names the young words, the bubble keeping line breaks). `pending`: what Surasura is still
  // doing (its words instead of "— new"). An episode in New arrivals (`arrival`): its N new is New arrivals' estimate,
  // its words listed once it has a place in the order.
  function parts(s) {
    const counted = s.pct != null && s.fresh !== false; // (not current: a dash, never the last figure as today's)
    const pct = counted ? s.pct + '%' : '—';
    const known = s.score === 'sentences' ? 'sentences known' : 'known';
    const wait = s.new == null && s.fresh !== false ? pendingOf(s) : null;
    const bits = [wait ? wait[0] : `${s.new == null ? '—' : s.new} new`];
    if (s.cards > 0) bits.push(`🃏 ${s.cards} card${s.cards === 1 ? '' : 's'}`);
    const young = s.young_words && s.young_words.length ? s.young_words.filter((w) => typeof w === 'string') : [];
    const fresh = newList(s);
    const lists = [];
    let hint;
    if (wait) hint = wait[1];
    else if (s.new == null) {
      hint = s.fresh === false ? 'Generate in Surasura to count its new words.'
        : 'New words are counted for episodes in your learning order.'; // (Finished)
    }
    else if (s.arrival === true && !fresh.words.length) {
      hint = s.new ? `${s.new} if you start it next. Its words show once it's in your learning order.` : LINE;
    }
    else hint = LINE;
    // (the young words go behind the press beside the new ones: never alone behind "48 new ›"; else in the ?)
    if (s.new != null && !wait && fresh.words.length) {
      lists.push({ head: NEW, words: fresh.words, more: fresh.more });
      if (young.length) lists.push({ head: YOUNG, words: young.map((w) => [w, '']), more: s.young_more > 0 ? s.young_more : 0 });
    }
    else if (young.length) hint += '\n\n' + YOUNG + '\n' + list(young, s.young_more);
    const cards = s.cards > 0 ? bits.slice(1).join(' · ') : '';
    return { pct, band: counted && BAND[s.band] ? s.band : 'plain', known, rest: bits.join(' · '), newBit: bits[0], lists, hint,
      lang: typeof s.language === 'string' ? s.language : '',
      bare: !counted && s.new == null, cards, removed: s.removed === true, pending: wait ? wait[0] : '' }; // bare: nothing
    // counted yet, the line says only that it's in Surasura (and `pending`, what it is doing); removed: in his Removed
    // (its figures still shown: a real watch brings it back)
  }

  // The score before Send (CONTRACT.md v10): how hard a video NOT in Surasura is, New arrivals' own estimate. `r`: what
  // the popup holds for it — the delivery's answer ({status: 'ok', answer} | 'pending' | 'none' | 'refused' {kind, why}
  // | offline | busy | late | unsupported | badtoken | rejected | unasked) or the popup's own: 'scoring', 'notrack'
  // (Netflix / Disney+: no track in the library's language), 'nocc' (YouTube lists no captions in it), 'live',
  // 'captions' (YouTube: none from the page or the player, and no download for it). `o`: {language, site}.
  // -> {lead, pct, tail, band, cls, hint, study, press, tick, plain, newBit, lists}: the line is lead + pct (in its band's
  // colour) + tail (with `lists`, lead's `newBit` is the press that shows them: `parts`'); `study` ▶ can open; `press` the line is a 📊 press (past the day's automatic fetches); `tick` the risk tick
  // is the way on (state ③); `plain` today's "Not in Surasura" (an older Surasura, no pairing). Words PROVISIONAL.
  const LANG_NAME = { ja: 'Japanese', zh: 'Chinese' };
  function scoreParts(r, o) {
    o = o || {};
    const name = LANG_NAME[o.language] || 'its language';
    const subs = o.site === 'youtube' ? 'captions' : 'subtitles';
    const out = (lead, cls, hint, more) => Object.assign({ lead, pct: '', tail: '', band: 'plain', cls: cls || '', hint: hint || '',
      study: false, press: false, tick: false, plain: false, newBit: '', lists: [] }, more || {});
    const st = r && r.status;
    if (st === 'scoring' || st === 'pending') {
      return out('⏳ scoring…', 'muted', r.pending === 'transcript' ? `Surasura is fetching its ${name} captions' text, then counts its words against yours.`
        : 'Surasura is counting this video\'s words against yours.');
    }
    if (st === 'ok') {
      const a = r.answer || {};
      const counted = a.pct != null && a.fresh !== false;
      const pct = counted ? a.pct + '%' : '—';
      const what = a.score === 'sentences' ? 'sentences' : 'words';
      const known = a.score === 'sentences' ? ' sentences known' : ' known';
      const sofar = a.partial === true ? ' so far' : '';
      const plan = a.new != null;
      const lines = typeof a.lines === 'number' ? a.lines : null;
      const blocks = [(plan ? `If you watch it next: about ${a.new} word${a.new === 1 ? '' : 's'} you don't know yet.` : 'Generate in Surasura once to count its new words.') +
        (counted ? ` ${a.pct}% of its ${what} you know already.` : '')];
      const fresh = newList(a); // (its words: behind the *~N new ›* press, UKAI-POPUP)
      blocks.push((lines != null ? `From ${lines} line${lines === 1 ? '' : 's'}${sofar} of its ${a.asr === true ? 'automatic ' : ''}${name} ${subs}. ` : '') +
        'Nothing is added until you Send it.');
      return out(plan ? `📊 ~${a.new} new${sofar} · ` : '📊 ', '', blocks.join('\n\n'), {
        pct, tail: plan ? known : known + ' · — new', band: counted && BAND[a.band] ? a.band : 'plain',
        study: plan && a.study === true, newBit: plan ? `~${a.new} new${sofar}` : '',
        lists: plan && fresh.words.length ? [{ head: NEW, words: fresh.words, more: fresh.more }] : [], lang: o.language || '' });
    }
    if (st === 'none') {
      return r.none === 'no-words' ? out(`— No words to count in its ${subs}`, 'muted', 'Every line is music marks or no word at all.')
        : out(`— No ${name} captions`, 'muted', 'Surasura found no caption text for it.');
    }
    if (st === 'nocc') return out(`— No ${name} captions`, 'muted', `YouTube lists no ${name} captions for this video.`);
    if (st === 'live') return out('— Live now: no captions to count yet', 'muted', 'Open Ukai again once the stream has ended.');
    if (st === 'notrack') {
      return out(`— Turn on ${name} subtitles to see how hard it is`, 'muted', 'Pick them in the player and let it play a few seconds, then open Ukai again.');
    }
    if (st === 'captions') return out(`📊 Turn on ${name} captions to see how hard it is`, 'muted', 'Turn CC on in the player, then open Ukai again.');
    if (st === 'refused' && r.kind === 'risk') {
      return out(`📊 Turn on ${name} captions to see how hard it is`, 'muted', 'Or tick the box: Surasura then fetches the captions\' text by itself.', { tick: true });
    }
    if (st === 'refused' && r.kind === 'cap') {
      return out('📊 How hard is it?', '', r.why || 'Surasura fetched its day\'s captions by itself already: press to fetch this one\'s.', { press: true });
    }
    if (st === 'refused') return out('— ' + (r.why || 'Surasura said no'), 'muted', '');
    if (st === 'offline') return out('⏳ Start Surasura to see how hard it is', 'muted', 'Ukai asks again when you open it with Surasura running.');
    if (st === 'busy') return out('⏳ Surasura is busy: open Ukai again in a moment', 'muted', '');
    if (st === 'late') return out('— No figure in a minute: open Ukai again', 'muted', 'Surasura was still counting or fetching it.');
    return out('Not in Surasura', 'muted', '', { plain: true }); // an older Surasura, no pairing, a body it refused
  }

  // The icon's mark: "72%" in its band's colour; nothing with no figure.
  function badge(s) {
    if (!s || !s.in_library || s.pct == null || s.fresh === false) return { text: '' };
    const band = BAND[s.band] ? s.band : 'plain';
    return { text: s.pct + '%', color: BAND[band], ink: BAND_INK[band] };
  }

  // The figures kept for a video (chrome.storage.session), or null: none, or older than TTL (PENDING_TTL while
  // Surasura is still bringing it in or counting it: its % comes soon, the minute's look asks again).
  async function kept(session, v, now) {
    try {
      const all = (await session.get('stats')).stats || {};
      const k = all[keyOf(v)];
      return k && now - k.at < (pendingOf(k.s) ? PENDING_TTL : TTL) ? k.s : null;
    } catch (e) { return null; }
  }
  // keep and drop one at a time (each reads, changes and writes the one `stats` object: a keep finishing after a
  // drop would bring back what was dropped)
  let line = Promise.resolve();
  const inTurn = (fn) => { const p = line.then(fn, fn); line = p.catch(() => {}); return p; };
  function keep(session, v, s, now) { return inTurn(() => keepNow(session, v, s, now)); }
  async function keepNow(session, v, s, now) {
    try {
      const all = (await session.get('stats')).stats || {};
      all[keyOf(v)] = { at: now, s };
      const keys = Object.keys(all).sort((a, b) => all[b].at - all[a].at);
      for (const k of keys.slice(KEPT)) delete all[k];
      await session.set({ stats: all });
    } catch (e) { /* best effort: asked again next time */ }
  }
  function drop(session, v) { return inTurn(() => dropNow(session, v)); }
  async function dropNow(session, v) {
    try {
      const all = (await session.get('stats')).stats || {};
      if (!(keyOf(v) in all)) return;
      delete all[keyOf(v)];
      await session.set({ stats: all });
    } catch (e) { /* best effort */ }
  }

  // The badge setting (`badge` in chrome.storage.local): on unless turned off.
  const badgeOn = (local) => local.badge !== false;

  const api = { TTL, PENDING_TTL, KEPT, AGAIN_SOON_MS, AGAIN_DOWNLOAD_MS, AGAIN_MS, againIn, BAND, videoOf, keyOf, parts, scoreParts, badge, kept, keep, drop, badgeOn };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.UkaiStats = api;
})(typeof self !== 'undefined' ? self : globalThis);
