// Popup: pairing with Surasura. One Allow in Surasura's window, nothing typed or matched: Ukai asks and shows
// the answer (contract 7: Surasura knows Ukai by its fixed id, so there is no code). The ask and the once-a-second
// wait run in the background (src/background.js), so the popup may close meanwhile: this box only draws what storage
// holds, again on each change.
function initPair() {
  const box = document.getElementById('pair');
  const el = (tag, text, props) => Object.assign(document.createElement(tag), { textContent: text || '' }, props || {});
  let note = null; // [text, class] about the last Connect press, kept until the next one

  const Q = self.UkaiHint;
  // [words, class, the ? line]
  const askWords = (r) => ({
    offline: ['⏳ Start Surasura, then press Connect', 'bad'],
    busy: ['⏳ Surasura is busy: try again in a moment', 'bad', r.why],
    closed: ['Open Surasura\'s window, then press Connect', 'bad'],
    unsupported: ['⚠ Update Surasura to connect Ukai', 'bad', 'This Surasura can\'t pair with Ukai yet.'],
    rejected: ['✗ Surasura said no', 'bad', r.why],
  }[r.status] || ['✗ Couldn\'t ask Surasura', 'bad', r.why || 'no answer']);
  const claimWords = (r) => ({ // the background's answer, kept in pairResult
    denied: ['You pressed Not now in Surasura', 'bad'],
    gone: ['⏳ The question ran out: press Connect again', 'bad'],
    offline: ['⏳ Surasura stopped answering', 'bad', 'Press Connect when it runs.'],
    rejected: ['✗ Surasura said no', 'bad', r.why],
    // (W11: while it waited for Surasura to start, Surasura answered these)
    closed: ['Open Surasura\'s window, then press Connect', 'bad'],
    unsupported: ['⚠ Update Surasura to connect Ukai', 'bad', 'This Surasura can\'t pair with Ukai yet.'],
  }[r.status] || null);

  async function draw() {
    const { token, lostToken } = await chrome.storage.local.get(['token', 'lostToken']);
    const { pending, pairResult } = await chrome.storage.session.get(['pending', 'pairResult']);
    if (token && !pending) { box.hidden = true; return; }
    box.hidden = false;
    const parts = [];
    if (pending && !pending.pair) {
      // W11: Surasura not running when Connect was pressed: Ukai asks by itself until it starts
      parts.push(Q.line('⏳ Start Surasura: Ukai connects by itself', 'Then press Allow in Surasura\'s window.'));
      const b = el('button', 'Cancel');
      b.onclick = () => { note = null; chrome.storage.session.remove('pending'); };
      parts.push(b);
    } else if (pending) {
      parts.push(Q.line('🔗 Press Allow in Surasura', 'Surasura\'s window asks: Allow 鵜 Ukai?'));
      const b = el('button', 'Cancel');
      b.onclick = () => { note = null; chrome.storage.session.remove('pending'); }; // the background stops asking
      parts.push(b);
    } else {
      // only when a 401 removed a token Ukai had (lostToken): before any pairing it is the plain box
      if (lostToken) parts.push(Q.line('🔗 Surasura doesn\'t know Ukai any more: connect again', '', 'bad'));
      else parts.push(Q.line('🔗 Connect to Surasura', 'You press Allow in Surasura. Nothing to copy or type.'));
      const n = note || (pairResult && claimWords(pairResult));
      if (n) parts.push(Q.line(n[0], n[2], n[1]));
      const b = el('button', 'Connect');
      b.onclick = () => { b.disabled = true; start(); };
      parts.push(b);
    }
    box.replaceChildren(...parts);
  }

  async function start() {
    note = null;
    await chrome.storage.session.remove('pairResult');
    // bounded: a background that failed to load answers nothing, and Connect would wait for good
    const r = await self.SurasuraDelivery.bounded(chrome.runtime.sendMessage({ type: 'pair' }), 20000).catch(() => null);
    if (!r || (r.status !== 'asked' && r.status !== 'starting')) note = askWords(r || {});
    draw();
  }

  chrome.storage.onChanged.addListener((ch) => {
    if (['token', 'lostToken', 'pending', 'pairResult'].some((k) => k in ch)) draw();
  });
  draw();
  return { need: draw }; // a 401 elsewhere in the popup: the token is gone already, the box shows Connect
}
