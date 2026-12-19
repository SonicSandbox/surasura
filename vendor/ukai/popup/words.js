// The words behind a line's *N new ›* (UKAI-POPUP). The popup is as big as its page, and a hover bubble is drawn inside
// it: the ? that listed the words was cut off. So a press on *N new ›* grows the popup in place with the list — real
// content, the browser makes the popup taller — each word with its reading beside it, in the line's order (the
// episode's most used first); a second press or Esc folds it. It starts folded every time the popup opens (Sonic
// 12-18: "I want the words hidden by default and clean"; the old kept `wordsOpen` is never read). A long list scrolls
// inside its own box (the popup is 600 px high at most). One line holds a list at a time (#stats: the episode line or
// the score). Words PROVISIONAL.
(function (root) {
  const doc = root.document;
  let open = false, shown = null, made = 0;

  // a reading worth showing: in hiragana (the plan keys Japanese in katakana); none when it reads as written (a kana
  // word) or the plan keeps none (Chinese)
  const hira = (t) => t.replace(/[ァ-ヶ]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60));
  const reading = (word, r) => (r && hira(r) !== hira(word) ? hira(r) : '');

  function apply() {
    if (!shown) return;
    shown.button.setAttribute('aria-expanded', String(open));
    shown.list.hidden = !open;
  }
  function set(v) {
    open = v;
    apply();
  }
  const ready = Promise.resolve(); // (folded at every open: nothing to read first)

  const NEW = '🆕 New'; // (src/stats.js's head of the new words)
  const el = (tag, cls, text) => Object.assign(doc.createElement(tag), cls ? { className: cls } : {}, text != null ? { textContent: text } : {});

  // ✓ Known on a new word, one press, and its ↩ (ANTICIPATE a, CONTRACT.md v12): `root.UkaiWords.marker` set by the
  // popup — {ready: Promise<bool> (this Surasura takes it), mark(lang, word) -> {status, undo_id, why},
  // undo(lang, id) -> {status, why}} — else no button (an older Surasura). Only the 🆕 New words: a 🌱 Young one has
  // its card already. Words PROVISIONAL.
  function known(li, w, lang) {
    const m = root.UkaiWords.marker;
    if (!m || !lang) return;
    const b = el('button', 'mark', '✓');
    b.type = 'button';
    let undoId = null;
    const as = (text, hint, cls) => {
      b.textContent = text;
      b.dataset.hint = hint;
      b.setAttribute('aria-label', hint + ': ' + w);
      li.className = cls === 'known' ? 'known' : '';
    };
    as('✓', 'I know it');
    b.onclick = async () => {
      b.disabled = true;
      const r = await (undoId ? m.undo(lang, undoId) : m.mark(lang, w)).catch(() => ({ status: 'busy' }));
      b.disabled = false;
      if (r.status === 'ok' && !undoId) { undoId = r.undo_id || null; if (undoId) as('↩', 'Known in Surasura · Undo', 'known'); else { as('✓', 'Known in Surasura', 'known'); b.disabled = true; } }
      else if (r.status === 'ok') { undoId = null; as('✓', 'I know it'); }
      else as(undoId ? '↩' : '✓', r.why || ({ offline: 'Not marked: Surasura isn\'t running', badtoken: 'Not marked: not connected' }[r.status] || 'Not marked: Surasura is busy'), undoId ? 'known' : '');
    };
    m.ready.then((ok) => { if (ok) li.append(b); }, () => {}); // (an older Surasura: no button at all)
  }

  // `lists` (src/stats.js parts' / scoreParts'), `label` the line's "17 new", `lang` its words' language (ja / zh: the
  // browser's glyphs for it) -> {button, list}: the press for the line and the list to put after the line. The latest
  // made is the one Esc and the kept state act on.
  function make(lists, label, lang) {
    const id = 'words-' + (++made);
    const b = el('button', 'fold');
    b.type = 'button';
    b.append(label + ' ', el('span', 'chev', '›'));
    b.setAttribute('aria-controls', id);
    const box = el('div', 'words');
    box.id = id;
    if (lang) box.lang = lang;
    box.tabIndex = 0; // (it scrolls: reachable by keyboard)
    box.setAttribute('role', 'region');
    box.setAttribute('aria-label', label);
    for (const L of lists) {
      if (lists.length > 1) box.append(el('p', 'head', L.head));
      const ul = el('ul');
      for (const [w, r] of L.words) {
        const li = el('li');
        li.append(el('span', 'w', w));
        const rd = reading(w, r);
        if (rd) li.append(el('span', 'rd', rd));
        if (L.head === NEW) known(li, w, lang);
        ul.append(li);
      }
      if (L.more) ul.append(el('li', 'more', `+${L.more} more`));
      box.append(ul);
    }
    b.onclick = () => set(!open);
    shown = { button: b, list: box };
    apply();
    return shown;
  }
  // Esc with the list open folds it, and is taken (the popup stays); folded, Esc is the browser's (it closes the popup).
  // A list not on screen (its line redrawn without one, its box hidden after a Send: no offsetParent) takes no key.
  if (doc) {
    doc.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape' || !open || !shown || shown.list.hidden || shown.list.offsetParent === null) return;
      e.preventDefault();
      const inside = shown.list.contains(doc.activeElement);
      set(false);
      if (inside) shown.button.focus();
    });
  }

  root.UkaiWords = { make, ready, reading, marker: null };
})(typeof self !== 'undefined' ? self : globalThis);
