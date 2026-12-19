// The ? hint, as Surasura's Settings word their rows: a short label, and the one succinct line that explains it behind a
// small ? beside it. The bubble shows on hover (after 380 ms; 60 ms when another showed just before), on keyboard focus,
// and on a click / Enter / Space on the ?; leaving, a blur, a scroll or Esc hides it. Above its control, flipped below
// at the top. Any element with `data-hint` gets the bubble (the gear too). UkaiHint.mark(text) makes the ?.
// The popup is only as tall as its page and draws nothing past it: a bubble that would end below the page makes the
// page that much taller while it shows (the browser grows the popup to it), and lets it go when it hides (UKAI-POPUP).
(function (root) {
  const doc = root.document;
  if (!doc) return;
  let bubble = null, owner = null, timer = null, lastHide = 0, byClick = false;

  function show(el) {
    clearTimeout(timer);
    if (!bubble) {
      bubble = doc.createElement('div');
      bubble.className = 'hint-bubble';
      bubble.setAttribute('role', 'tooltip');
      doc.body.appendChild(bubble);
    }
    owner = el;
    byClick = false;
    bubble.textContent = el.dataset.hint;
    bubble.hidden = false;
    bubble.style.left = '0px';
    bubble.style.top = '0px';
    const r = el.getBoundingClientRect(), b = bubble.getBoundingClientRect();
    const w = doc.documentElement.clientWidth;
    const left = Math.max(6, Math.min(r.left + r.width / 2 - b.width / 2, w - b.width - 6));
    const top = r.top - b.height - 6 >= 0 ? r.top - b.height - 6 : r.bottom + 6;
    bubble.style.left = left + 'px';
    bubble.style.top = top + 'px';
    doc.body.style.minHeight = ''; // (measured without the last bubble's room: one ? to the next)
    const need = Math.ceil(top + b.height + 6 + (root.scrollY || 0));
    if (need > doc.documentElement.scrollHeight) doc.body.style.minHeight = need + 'px';
  }
  function hide() {
    clearTimeout(timer);
    if (bubble && !bubble.hidden) { bubble.hidden = true; lastHide = Date.now(); doc.body.style.minHeight = ''; }
    owner = null;
  }
  const target = (e) => (e.target && e.target.closest ? e.target.closest('[data-hint]') : null);

  doc.addEventListener('mouseover', (e) => {
    const el = target(e);
    if (!el && owner && (!owner.isConnected || owner.offsetParent === null)) hide(); // its ? redrawn away or hidden under the mouse
    if (!el || el === owner) return;
    clearTimeout(timer);
    timer = setTimeout(() => show(el), Date.now() - lastHide < 500 ? 60 : 380);
  });
  doc.addEventListener('mouseout', (e) => {
    const el = target(e);
    if (el && !(e.relatedTarget && el.contains(e.relatedTarget))) hide();
  });
  // shown by Tab: Enter / Space then hides it (a keyboard user's first press is never one that does nothing)
  doc.addEventListener('focusin', (e) => { const el = target(e); if (el && el.matches(':focus-visible')) { show(el); byClick = true; } });
  doc.addEventListener('focusout', (e) => { if (target(e)) hide(); });
  doc.addEventListener('click', (e) => {
    const el = target(e);
    if (el && el.classList.contains('q')) {
      e.preventDefault(); // a ? inside a <label> never ticks its box
      // a press shows it (also when the hover already did); a second press hides it
      if (owner === el && byClick) hide();
      else { show(el); byClick = true; }
    }
    else hide();
  });
  doc.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { hide(); return; }
    const el = target(e);
    if (el && el.classList.contains('q') && (e.key === 'Enter' || e.key === ' ')) {
      e.preventDefault();
      if (owner === el && byClick) hide();
      else { show(el); byClick = true; }
    }
  });
  root.addEventListener('scroll', hide, true);

  // the ?: reachable by Tab, named for a screen reader by its line
  function mark(text) {
    const q = doc.createElement('span');
    q.className = 'q';
    q.textContent = '?';
    q.tabIndex = 0;
    q.setAttribute('role', 'button');
    q.setAttribute('aria-label', 'About: ' + text);
    q.dataset.hint = text;
    return q;
  }
  // a short line with its ? (none when `hint` is empty)
  function line(text, hint, cls) {
    const p = doc.createElement('p');
    p.className = 'line' + (cls ? ' ' + cls : '');
    p.append(doc.createTextNode(text));
    if (hint) p.append(mark(hint));
    return p;
  }
  root.UkaiHint = { mark, line, hide };
})(typeof self !== 'undefined' ? self : globalThis);
