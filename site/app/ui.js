// Small helpers for building pages, talking to screen readers, and dialogs.
export const $ = (s, el = document) => el.querySelector(s);
export const $$ = (s, el = document) => [...el.querySelectorAll(s)];

/** h('button.go#x', { onclick }, 'Text', child) */
export function h(tag, props, ...kids) {
  const [, name, rest] = /^([a-z0-9]*)(.*)$/i.exec(tag);
  const el = document.createElement(name || 'div');
  for (const m of rest.matchAll(/([.#])([\w-]+)/g)) if (m[1] === '.') el.classList.add(m[2]); else el.id = m[2];
  if (props && (typeof props !== 'object' || props instanceof Node || Array.isArray(props))) { kids.unshift(props); props = null; }
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'style' && typeof v === 'object') for (const [a, b] of Object.entries(v)) el.style.setProperty(a, b);
    else if (k in el && !k.startsWith('aria') && typeof v !== 'string') el[k] = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...kids.flat(3).filter((x) => x !== null && x !== undefined && x !== false));
  return el;
}

export const clock = (t) => { t = Math.max(0, Math.floor(t)); const s = String(t % 60).padStart(2, '0'); return t >= 3600 ? `${Math.floor(t / 3600)}:${String(Math.floor(t / 60) % 60).padStart(2, '0')}:${s}` : `${Math.floor(t / 60)}:${s}`; };
export const plural = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;
export const size = (b) => (b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : b >= 1e6 ? `${Math.round(b / 1e6)} MB` : `${Math.max(1, Math.round(b / 1e3))} KB`);
export function long(s) {
  const m = Math.round(s / 60), hr = Math.floor(m / 60);
  if (s < 50) return 'less than a minute';
  if (m < 60) return plural(m, 'minute');
  return m % 60 ? `${plural(hr, 'hour')} ${plural(m % 60, 'minute')}` : plural(hr, 'hour');
}
/** A guess shouldn't look exact: 23 minutes becomes "about 25 minutes". */
export function about(s) {
  if (s < 50) return 'less than a minute';
  const m = s / 60, step = m < 5 ? 1 : m < 60 ? 5 : m < 180 ? 15 : 30;
  return 'about ' + long(Math.max(1, Math.round(m / step)) * step * 60);
}
export const cap = (s) => s[0].toUpperCase() + s.slice(1);

let last = '';
/** Said by screen readers, seen by nobody. */
export function announce(text) {
  if (!text || text === last) return;
  last = text;
  const el = $('#live');
  el.textContent = '';
  setTimeout(() => { el.textContent = text; }, 60);
}

let hide = 0;
export function toast(text, action) {
  const el = $('#toast');
  el.replaceChildren(h('span', text), action ? h('button.lnk', { type: 'button', onclick: () => { el.hidden = true; action.run(); } }, action.text) : '');
  el.hidden = false;
  clearTimeout(hide);
  hide = setTimeout(() => { if (!el.matches(':hover, :focus-within')) el.hidden = true; }, action ? 9000 : 5000);
}

/** A question in a dialog. Resolves with the value of the button, or null. */
export function ask({ title, body, buttons, tone = '', wide = false }) {
  return new Promise((ok) => {
    const back = document.activeElement;
    const d = h(`dialog.ask${wide ? '.wide' : ''}`, { 'aria-labelledby': 'ask-title' },
      h(`div.sheet${tone}`, h('div.stack',
        h('h2#ask-title', { tabindex: '-1' }, title), body,
        h('div.row', buttons.map((b, i) => h(b.main ? 'button.go' : 'button.btn', { type: 'button', autofocus: i === 0 && !b.danger, onclick: () => { d.returnValue = b.value; d.close(b.value); } }, b.text))))));
    d.addEventListener('click', (e) => { if (e.target === d) d.close(''); });
    d.addEventListener('close', () => { d.remove(); back?.isConnected && back.focus?.({ preventScroll: true }); ok(d.returnValue || null); });
    document.body.append(d);
    if (d.showModal) d.showModal(); else d.setAttribute('open', '');
  });
}

export const icon = (d, n = 20) => { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', '0 0 20 20'); s.setAttribute('width', n); s.setAttribute('height', n); s.setAttribute('aria-hidden', 'true'); s.classList.add('ic'); const p = document.createElementNS('http://www.w3.org/2000/svg', 'path'); p.setAttribute('d', d); s.append(p); return s; };
export const I = { left: 'M12 4l-6 6 6 6', right: 'M8 4l6 6-6 6' };

export const read = (k, d) => { try { return JSON.parse(localStorage.getItem('boardlift.' + k)) ?? d; } catch { return d; } };
export const write = (k, v) => { try { if (v === null) localStorage.removeItem('boardlift.' + k); else localStorage.setItem('boardlift.' + k, JSON.stringify(v)); } catch { /* private window */ } };
