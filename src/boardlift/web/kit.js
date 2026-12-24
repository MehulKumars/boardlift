// Small helpers shared by all views.
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export const app = $('#app');
export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
export const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
export const bytes = n => n > 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.ceil(n / 1e3)} KB`;
export function clock(t) {
  t = Math.floor(t || 0);
  const h = Math.floor(t / 3600), m = Math.floor(t / 60) % 60, s = String(t % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
}

const svg = (d, w = 2) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
export const icon = {
  left: svg('<path d="m15 5-7 7 7 7"/>', 2.4),
  right: svg('<path d="m9 5 7 7-7 7"/>', 2.4),
  again: svg('<path d="M4 12a8 8 0 1 0 2.5-5.8M4 4v4.500h4.500"/>'),
  crop: svg('<path d="M6 2v16h16M2 6h16v16"/>'),
  off: svg('<path d="M3 3l18 18M10 6.200A9 9 0 0 1 12 6c6 0 10 6 10 6a17 17 0 0 1-3.300 3.800M6.500 7.500A17 17 0 0 0 2 12s4 6 10 6a10 10 0 0 0 4.300-1"/>'),
  on: svg('<path d="M2 12s4-6 10-6 10 6 10 6-4 6-10 6S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>'),
  play: svg('<path d="M7 4v16l13-8z"/>'),
  folder: svg('<path d="M3 6h6l2 3h10v10H3z"/>'),
  pdf: svg('<path d="M6 2h9l5 5v15H6zM15 2v5h5M9.500 13h7M9.500 17h5"/>', 1.7),
  trash: svg('<path d="M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7"/>'),
  link: svg('<path d="M10 14a4.500 4.500 0 0 0 6.400 0l3.200-3.200a4.500 4.500 0 0 0-6.400-6.400L12 5.600M14 10a4.500 4.500 0 0 0-6.400 0l-3.200 3.200a4.500 4.500 0 0 0 6.400 6.400L12 18.400"/>'),
  film: svg('<rect x="3" y="5" width="18" height="14" rx="2.500"/><path d="m10 9.200 5 2.800-5 2.800z"/>'),
  sun: svg('<circle cx="12" cy="12" r="4"/><path d="M12 3v1.500M12 19.500V21M3 12h1.500M19.500 12H21M5.600 5.600l1.100 1.100M17.300 17.300l1.100 1.100M5.600 18.400l1.100-1.100M17.300 6.700l1.100-1.100"/>'),
  moon: svg('<path d="M20 14.500A8.500 8.500 0 0 1 9.500 4 8.500 8.500 0 1 0 20 14.500z"/>'),
  check: svg('<path d="m5 12.500 4.500 4.500L19 7.500"/>', 2.6),
  eraser: svg('<path d="m4 15 9.500-9.500a2 2 0 0 1 2.800 0l3.200 3.200a2 2 0 0 1 0 2.800L12 19H8zM9 10l6 6M12 19h8"/>'),
  alert: svg('<path d="M12 8.500v4.500M12 16.500v.01M10.300 4.200 2.800 17.500A2 2 0 0 0 4.500 20.500h15a2 2 0 0 0 1.700-3L13.700 4.200a2 2 0 0 0-3.400 0z"/>'),
  time: svg('<circle cx="12" cy="12" r="8.500"/><path d="M12 7.500V12l3 2"/>'),
  pause: svg('<path d="M8.500 5v14M15.500 5v14"/>', 2.6),
  more: svg('<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>', 2.6),
};

export async function api(path, o = {}) {
  let r;
  if (o.body !== undefined) o = { ...o, body: JSON.stringify(o.body), headers: { 'Content-Type': 'application/json' } };
  try { r = await fetch(path, o); } catch { throw new Error('Boardlift isn\'t answering. Is it still open?'); }
  const d = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok) throw new Error(d?.error || `Error ${r.status}`);
  return d;
}
export const post = (path, body = {}) => api(path, { method: 'POST', body });

// The lecture's title doubles as its progress bar: a highlighter runs over it, line by line
export const marked = (text, v = 0) => `<span class="hl" style="--v:${v}"><span>${esc(text)}</span></span>`;

const theme = () => document.documentElement.dataset.theme;
export const themeButton = () => `<button class="btn icon plain" data-theme-switch aria-label="Switch between light and dark" title="Light or dark">${icon.sun}${icon.moon}</button>`;
document.addEventListener('click', e => {
  if (!e.target.closest('[data-theme-switch]')) return;
  const t = theme() === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem('theme', t); } catch { /* ignore */ }
});

let timer;
export function toast(text, label, fn) {
  const t = $('#toast');
  t.innerHTML = `<span>${esc(text)}</span>${label ? `<button>${esc(label)}</button>` : ''}`;
  if (label) $('button', t).onclick = () => { t.classList.remove('on'); fn(); };
  t.classList.add('on');
  clearTimeout(timer);
  timer = setTimeout(() => t.classList.remove('on'), label ? 7000 : 4500);
}
export const hush = () => $('#toast').classList.remove('on');
export const fail = e => toast(e.message);

export function dialog(html) {
  const d = document.createElement('dialog');
  d.innerHTML = html;
  document.body.append(d);
  d.addEventListener('close', () => d.remove());
  d.addEventListener('click', e => { if (e.target === d) d.close(); });
  d.showModal();
  return d;
}
export const ask = (title, text, yes) => new Promise(done => {
  const d = dialog(`<form method="dialog" class="dlg"><h2>${esc(title)}</h2><p class="soft">${esc(text)}</p><div class="acts"><button class="btn plain" value="">Cancel</button><button class="btn go" value="yes">${esc(yes)}</button></div></form>`);
  d.addEventListener('close', () => done(d.returnValue === 'yes'));
});

// settings that survive a restart; storage can be blocked, then defaults are fine
export const saved = (k, d) => { try { return { ...d, ...JSON.parse(localStorage.getItem(k) || '{}') }; } catch { return { ...d }; } };
export const keep = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* ignore */ } };
