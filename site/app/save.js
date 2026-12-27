// Saving the pages as a PDF. The PDF is written by the same Python as in the desktop app.
import { h, announce, toast, plural, read, write, size } from './ui.js';
import { show, trouble } from './app.js';
import { Engine, Problem, needs, prepare, canShare, canSwitch } from './run.js';
import * as store from './store.js';

export async function open(l) {
  const pages = l.pages.filter((p) => p.include);
  if (!pages.length) { trouble(new Problem('no-pages')); return null; }
  const o = { per_page: 1, paper: /^en-(US|CA)|^es-MX|^fr-CA/.test(navigator.language) ? 'letter' : 'a4', contents: true, times: true, notes: true, search: true, quality: 'normal', ...read('paper', {}) };
  const urls = [];
  let engine = null, alive = true, ready = null, sheet = 0;
  const pics = new Map();
  const pic = async (p) => { if (!pics.has(p.id)) { const b = await store.picture(l.id, p.file); const u = b ? URL.createObjectURL(b) : ''; urls.push(u); pics.set(p.id, u); } return pics.get(p.id); };

  const leaf = h('div.leaf.shot'), count = h('p', { style: 'font-weight:600;background:var(--paper);padding:4px 14px' }), before = h('button.btn', { type: 'button', onclick: () => { sheet--; draw(); } }, 'Back'), after = h('button.btn', { type: 'button', onclick: () => { sheet++; draw(); } }, 'Next');
  const seg = (label, key, list) => { const id = 's-' + key; return h('div', h('b', { id }, label), h('div.seg', { role: 'group', 'aria-labelledby': id, style: 'margin-top:8px' }, list.map(([v, t]) => h('button', { type: 'button', 'data-key': key, 'data-v': String(v), onclick: () => { o[key] = v; sheet = 0; changed(); } }, t)))); };
  const sw = (t, key) => h('label.sw', h('b', t), h('input', { type: 'checkbox', role: 'switch', checked: o[key], onchange: (e) => { o[key] = e.target.checked; changed(); } }));
  const button = h('button.go', { type: 'button', onclick: save }, 'Save the PDF'), info = h('p.soft.small', { role: 'status' }), bar = h('div.bar', { hidden: true, role: 'progressbar', 'aria-label': 'Writing the PDF', 'aria-valuemin': 0, 'aria-valuemax': 100 }, h('i')), extra = h('div.row');
  const el = h('div.screen.save', h('div.hill.pink'), h('div.hill.green'),
    h('header.top', h('a.logo', { href: '#/' }, 'Boardlift'), h('a.btn', { href: `#/lecture/${l.id}` }, 'Back to the pages')),
    h('main.cols#main', h('div.print', leaf, h('div.row', before, count, after)),
      h('div.sheet', h('div.stack', h('h1', { style: 'font-size:clamp(2rem,3.6vw,3rem)' }, 'Your PDF is ready to save'),
        h('div.row', { style: 'gap:18px 36px;align-items:start' }, seg('Pages on each sheet', 'per_page', [[1, '1'], [2, '2'], [4, '4']]), seg('Paper', 'paper', [['a4', 'A4'], ['letter', 'Letter'], ['screen', 'Screen']])),
        h('div.sws', { style: 'border-top:1px solid var(--line);padding-top:16px' }, sw('Contents page', 'contents'), sw('Time in the video on every page', 'times'), sw('Say where something stayed covered', 'notes'), sw('Words can be searched', 'search')),
        h('div', { style: 'display:grid;gap:12px' }, h('div.row', button, info), bar, extra)))));
  show(el, 'Save the PDF');

  function changed() { write('paper', o); ready = null; extra.replaceChildren(); button.textContent = 'Save the PDF'; draw(); }
  async function draw() {
    for (const b of el.querySelectorAll('[data-key]')) b.setAttribute('aria-pressed', String(String(o[b.dataset.key]) === b.dataset.v));
    const n = Math.ceil(pages.length / o.per_page);
    sheet = Math.min(n - 1, Math.max(0, sheet));
    // as the PDF does it: one slide across a sheet turned sideways, two stacked, four in a grid
    leaf.className = 'leaf shot ' + (o.paper === 'screen' ? 'screen16' : o.per_page === 2 ? (o.paper === 'a4' ? 'a4' : 'letter') : 'wide') + (o.per_page === 4 ? ' four' : '');
    const part = pages.slice(sheet * o.per_page, (sheet + 1) * o.per_page), u = await Promise.all(part.map(pic));
    if (!alive) return;
    leaf.replaceChildren(...part.map((p, i) => h('img', { src: u[i], alt: p.title || 'Page' })));
    count.textContent = `Sheet ${sheet + 1} of ${n}`;
    before.disabled = sheet === 0; after.disabled = sheet >= n - 1;
    if (!engine) info.textContent = `${plural(pages.length, 'page')} on ${plural(n, 'sheet')}`;
  }

  const file = () => new File([ready], (l.title.replace(/[<>:"/\\|?*\x00-\x1f]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 90) || 'Boards') + '.pdf', { type: 'application/pdf' });
  function hand() {
    const f = file(), u = URL.createObjectURL(f), a = h('a', { href: u, download: f.name });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(u), 60000);
    info.textContent = `Saved as ${f.name}, ${size(f.size)}. Look in your downloads.`;
    announce(info.textContent);
    button.textContent = 'Save it again';
    let can = false;
    try { can = navigator.canShare?.({ files: [f] }); } catch { /* not here */ }
    extra.replaceChildren(...[h('button.btn', { type: 'button', onclick: () => { const v = URL.createObjectURL(f); if (!window.open(v, '_blank')) toast('Your browser blocked the new tab. The PDF is in your downloads.'); setTimeout(() => URL.revokeObjectURL(v), 60000); } }, 'Open it'), can ? h('button.btn', { type: 'button', onclick: () => navigator.share({ files: [f], title: l.title }).catch(() => {}) }, 'Share') : null].filter(Boolean));
  }

  async function save() {
    if (ready) return hand();
    if (engine) return;
    if (!canShare() && !canSwitch()) return trouble(new Problem('needs-reload'));
    button.disabled = true; bar.hidden = false;
    const step = (v, t) => { bar.firstChild.style.transform = `scaleX(${v})`; bar.setAttribute('aria-valuenow', Math.round(v * 100)); info.textContent = t; };
    step(0.02, 'Getting ready');
    announce('Writing the PDF');
    try {
      await prepare(needs({ pdf: true }), (a, b) => step(0.02 + 0.2 * a / b, `Getting the last parts, ${size(a)} of ${size(b)}`));
      engine = new Engine({ file: null, set: {}, onevent: (e) => { if (e.type === 'progress') step(0.3 + 0.68 * e.value, `Writing, ${Math.round(e.value * 100)}%`); } });
      await engine.start({ disk: false, resume: false });
      step(0.3, 'Writing');
      const pictures = [];
      for (const p of pages) { const b = await store.picture(l.id, p.file); if (!b) throw new Problem('gone', p.file); pictures.push([p.file, await b.arrayBuffer()]); }
      const spec = pages.map((p) => ({ ...p, hidden: p.ok ? 0 : p.hidden, spots: p.ok ? [] : p.spots }));
      const b = await engine.pdf({ title: l.title, pages: spec, layout: o }, pictures);
      if (!alive) return;
      ready = new Blob([b], { type: 'application/pdf' });
      hand();
    } catch (e) {
      if (!alive) return;
      if (e.code === 'memory' && o.per_page < 4 && o.quality !== 'small') { o.quality = 'small'; toast('Saving with smaller pictures, because this device is short of memory.'); engine?.stop(); engine = null; button.disabled = false; return save(); }
      trouble(e);
    } finally { engine?.stop(); engine = null; button.disabled = false; bar.hidden = true; }
  }
  await draw();
  return () => { alive = false; engine?.stop(); urls.forEach((u) => URL.revokeObjectURL(u)); };
}
