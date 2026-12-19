// The words behind a line's *N new ›* (UKAI-POPUP). The popup is as big as its page, and a hover bubble is drawn inside
// it: the ? that listed the words was cut off. So a press on *N new ›* grows the popup in place with the list — real
// content, the browser makes the popup taller — each word with its reading beside it, in the line's order (the
// episode's most used first); a second press or Esc folds it. Open or folded is kept for the next popup
// (chrome.storage.local `wordsOpen`, this browser only). A long list scrolls inside its own box (the popup is 600 px
// high at most). One line holds a list at a time (#stats: the episode line or the score). Words PROVISIONAL.
(function (root) {
  const doc = root.document;
  const KEY = 'wordsOpen';
  let open = false, shown = null, made = 0, pressed = false;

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
    pressed = true;
    open = v;
    apply();
    try { chrome.storage.local.set({ [KEY]: v }).catch(() => {}); } catch (e) { /* reloaded */ }
  }
  // the kept state, read once as the popup opens (a line drawn before it came is set when it comes; a press before it
  // came wins)
  const ready = (async () => {
    let kept = false;
    try { kept = (await chrome.storage.local.get(KEY))[KEY] === true; } catch (e) { /* none kept: folded */ }
    if (!pressed) open = kept;
    apply();
  })();

  const el = (tag, cls, text) => Object.assign(doc.createElement(tag), cls ? { className: cls } : {}, text != null ? { textContent: text } : {});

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

  root.UkaiWords = { make, ready, reading };
})(typeof self !== 'undefined' ? self : globalThis);
