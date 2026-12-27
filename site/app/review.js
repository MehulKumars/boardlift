// Looking through the finished pages: compare, rename, crop, reorder, leave out, add a moment.
import { $, $$, h, ask, toast, announce, clock, plural, icon, I } from './ui.js';
import { S, show, go } from './app.js';
import * as store from './store.js';

export async function open(l) {
  const urls = new Map();
  const url = async (name) => {
    if (!urls.has(name)) { const b = await store.picture(l.id, name); urls.set(name, b ? URL.createObjectURL(b) : ''); }
    return urls.get(name);
  };
  const film = S.file && S.file.name === l.name && S.file.size === l.size ? S.file : null;
  let video = film ? URL.createObjectURL(film) : '', view = l.pages.length ? 'page' : 'video', tab = 'in', now = l.pages.find((p) => p.include) || l.pages[0] || null, alive = true, saving = 0;
  const keep = (extra) => { clearTimeout(saving); saving = setTimeout(() => store.save(l, extra), extra ? 0 : 250); };
  const flush = () => { clearTimeout(saving); return store.save(l); };
  const doubtful = (p) => p.hidden >= 0.012 && !p.ok;
  const lists = { in: () => l.pages.filter((p) => p.include), check: () => l.pages.filter((p) => p.include && doubtful(p)), out: () => l.pages.filter((p) => !p.include) };

  const name = h('input.name', { value: l.title, 'aria-label': 'Name of this lecture', maxlength: 120, onchange: () => { l.title = name.value.trim() || l.title; name.value = l.title; keep(); } });
  const saveBtn = h('button.go.y', { type: 'button', onclick: async () => { await flush(); go(`#/lecture/${l.id}/save`); } }, 'Save the PDF');
  const seg = h('div.seg', { role: 'group', 'aria-label': 'What to show' }, [['page', 'Page'], ['compare', 'Compare'], ['video', 'Video']].map(([k, t]) => h('button', { type: 'button', 'data-k': k, onclick: () => { view = k; draw(); } }, t)));
  const prev = h('button.btn.sq', { type: 'button', 'aria-label': 'Previous page', onclick: () => step(-1) }, icon(I.left)), next = h('button.btn.sq', { type: 'button', 'aria-label': 'Next page', onclick: () => step(1) }, icon(I.right));
  const place = h('div.page'), panel = h('div.stack'), tabs = h('div.tabs', { role: 'group', 'aria-label': 'Which pages' }), strip = h('ul.film', { 'aria-label': 'Pages' });
  const el = h('div.look', h('header.on-dark', h('a.logo', { href: '#/' }, 'Boardlift'), name, saveBtn),
    h('div.desk', h('main.stage#main', h('h1.sr', `Pages of ${l.title}`), l.warning ? h('p.note.small', 'People fill a large part of this video. Boardlift works best when slides fill the screen, so look through the pages with care.') : null, seg, h('div.view', prev, place, next)), h('aside.panel', { 'aria-label': 'This page' }, h('div.sheet', panel))),
    h('footer.strip', tabs, strip));
  show(el, l.title);
  document.addEventListener('keydown', keys);

  function step(d) {
    const L = lists[tab](), i = L.indexOf(now), n = L[Math.min(L.length - 1, Math.max(0, i + d))];
    if (n && n !== now) { now = n; draw(); announce(`${label(now)}, ${L.indexOf(now) + 1} of ${L.length}`); }
  }
  const label = (p) => p.title || `Board at ${clock(p.t)}`;

  async function draw() {
    const L = lists[tab]();
    if (!L.includes(now) && view !== 'video') now = L[0] || null;
    for (const b of $$('button', seg)) b.setAttribute('aria-pressed', b.dataset.k === view);
    const i = L.indexOf(now);
    prev.disabled = i <= 0; next.disabled = i < 0 || i >= L.length - 1;
    saveBtn.disabled = !lists.in().length;
    drawTabs(); drawStrip(); drawPanel();
    await drawPlace();
  }

  function drawTabs() {
    const n = { in: lists.in().length, check: lists.check().length, out: lists.out().length };
    tabs.replaceChildren(...[['in', `In the PDF, ${n.in}`], ['check', `To check, ${n.check}`], ['out', `Left out, ${n.out}`]].filter(([k]) => k === 'in' || n[k] || tab === k)
      .map(([k, t]) => h('button', { type: 'button', 'aria-pressed': String(tab === k), onclick: () => { tab = k; if (view === 'video' && l.pages.length) view = 'page'; draw(); } }, t)),
    h('span.soft.small.hide-s', { style: 'margin-left:auto' }, tab === 'in' ? 'Drag to reorder. Arrow keys move between pages.' : ''));
  }

  function drawStrip() {
    const L = lists[tab](), at = strip.scrollLeft;
    strip.replaceChildren(...L.map((p) => {
      const im = h('img.shot', { alt: '', loading: 'lazy' });
      url(p.file.replace('.jpg', '.thumb.jpg')).then((u) => { im.src = u; });
      const li = h('li', { draggable: tab === 'in' ? 'true' : null }, h(`button${doubtful(p) && p.include ? '.check' : ''}`, { type: 'button', 'aria-current': p === now ? 'true' : null, 'aria-label': `${label(p)}, at ${clock(p.t)}${doubtful(p) && p.include ? ', to check' : ''}`, onclick: () => { now = p; if (view === 'video') view = 'page'; draw(); } }, im, h('span', { 'aria-hidden': 'true' }, label(p))));
      li.ondragstart = (e) => { e.dataTransfer.setData('text/x-page', p.id); e.dataTransfer.effectAllowed = 'move'; };
      li.ondragover = (e) => { if ([...e.dataTransfer.types].includes('text/x-page')) { e.preventDefault(); li.classList.add('onto'); } };
      li.ondragleave = () => li.classList.remove('onto');
      li.ondrop = (e) => { const id = e.dataTransfer.getData('text/x-page'); if (!id) return; e.preventDefault(); e.stopPropagation(); const q = l.pages.find((x) => x.id === id); if (q && q !== p) { l.pages.splice(l.pages.indexOf(q), 1); l.pages.splice(l.pages.indexOf(p), 0, q); now = q; keep(); } draw(); };
      return li;
    }));
    if (!L.length) strip.append(h('li.soft.small', { style: 'padding:20px 0' }, tab === 'check' ? 'Nothing left to check.' : tab === 'out' ? 'Nothing is left out.' : 'No pages yet. Use Video to add moments.'));
    strip.scrollLeft = at;
    const c = $('[aria-current]', strip)?.parentElement;
    if (c && (c.offsetLeft < strip.scrollLeft || c.offsetLeft + c.offsetWidth > strip.scrollLeft + strip.clientWidth)) strip.scrollLeft = c.offsetLeft - strip.clientWidth / 2 + c.offsetWidth / 2;
  }

  let turn = 0;
  async function drawPlace() {
    const me = ++turn, p = now;
    if (view === 'video') return drawVideo(p);
    if (!p) return place.replaceChildren(h('p.soft', 'Nothing to show here.'));
    const u = await url(p.file), raw = view === 'compare' ? await url(p.file.replace('.jpg', '.raw.jpg')) : '';
    if (me !== turn || !alive) return;
    if (!u) return place.replaceChildren(h('p.wrong', 'The picture of this page isn\'t on this device any more. Make the pages again from the video.'));
    if (view === 'page') return place.replaceChildren(h('div.shot', h('img', { src: u, width: p.w, height: p.h, style: p.crop ? `clip-path:inset(${p.crop[1] * 100}% ${(1 - p.crop[2]) * 100}% ${(1 - p.crop[3]) * 100}% ${p.crop[0] * 100}%)` : '', alt: `${label(p)}.${p.text ? ' Text on it: ' + p.text.slice(0, 600) : ''}` })));
    if (!raw) return place.replaceChildren(h('p.soft', 'There\'s no video picture for this page.'));
    const box = h('div.shot.cmp', { style: '--at:50%' }, h('img', { src: u, alt: 'The finished page', width: p.w, height: p.h }), h('img.raw', { src: raw, alt: 'The same moment in the video' }), h('i'), h('span', { style: 'left:10px' }, 'Video'), h('span', { style: 'right:10px' }, 'Page'),
      h('input', { type: 'range', min: 0, max: 100, value: '50', 'aria-label': 'Slide between the video on the left and the page on the right', oninput: (e) => box.style.setProperty('--at', e.target.value + '%') }));
    place.replaceChildren(box);
  }

  function drawVideo(p) {
    if (!video) {
      const f = h('input', { type: 'file', accept: 'video/*,.mkv', hidden: true, onchange: () => {
        const x = f.files[0];
        if (!x) return;
        if (x.size !== l.size) { toast(`That's a different file. The lecture was "${l.name}".`); return; }
        video = URL.createObjectURL(x); S.file = x; draw();
      } });
      return place.replaceChildren(h('div.stack', { style: 'max-width:440px;text-align:center;align-items:center' }, h('p', `Boardlift doesn't keep your video. To watch it here, choose it again: ${l.name}`), h('button.btn', { type: 'button', onclick: () => f.click() }, 'Choose the video'), f));
    }
    const v = h('video', { src: video, controls: true, playsinline: true, preload: 'metadata', 'aria-label': 'The lecture' });
    v.onloadedmetadata = () => { v.currentTime = p ? p.t + 0.5 : Math.min(5, v.duration / 2); };
    v.onerror = () => place.replaceChildren(h('p.wrong', 'This browser can\'t play the video itself, but the pages are fine. Use Compare to check them.'));
    place.replaceChildren(h('div.stack', { style: 'width:100%;align-items:center;gap:14px' }, v, h('div.row', h('button.btn', { type: 'button', onclick: () => grab(v) }, 'Add this moment as a page'), h('span.soft.small', 'For anything that\'s missing.'))));
  }

  async function grab(v) {
    if (!v.videoWidth) return toast('Wait until the picture shows, then try again.');
    v.pause();
    const make = (w) => new Promise((ok) => { const c = document.createElement('canvas'); c.width = w; c.height = Math.round(w * v.videoHeight / v.videoWidth); c.getContext('2d').drawImage(v, 0, 0, c.width, c.height); c.toBlob((b) => ok([b, c.width, c.height]), 'image/jpeg', 0.92); });
    const [b, w, ht] = await make(Math.min(1920, v.videoWidth)), [t] = await make(640);
    if (!b) return toast('This moment couldn\'t be captured.');
    const n = Math.max(0, ...l.pages.map((x) => +x.id.slice(1) || 0)) + 1, id = 'p' + String(n).padStart(4, '0'), at = v.currentTime;
    const p = { id, kind: 'slide', title: `Board at ${clock(at)}`, t: at, until: at, seconds: 0, file: id + '.jpg', w, h: ht, section: '', visits: [], views: 1, hidden: 0, spots: [], recovered: 0, include: true, reason: '', note: '', crop: null, text: '' };
    const i = l.pages.findIndex((x) => x.t > at);
    l.pages.splice(i < 0 ? l.pages.length : i, 0, p);
    await store.save(l, new Map([[p.file, b], [id + '.thumb.jpg', t], [id + '.raw.jpg', b]]));
    now = p; tab = 'in';
    drawTabs(); drawStrip(); drawPanel(); saveBtn.disabled = false;
    toast(`Added as page ${lists.in().indexOf(p) + 1}`);
  }

  function drawPanel() {
    const p = now;
    if (!p) return panel.replaceChildren(h('h2', l.byHand ? 'Pick the moments you want' : 'No page here'), h('p', l.byHand && !l.pages.length ? 'Play the video, stop where the board is complete, and press "Add this moment as a page".' : 'Choose a page below.'));
    const change = () => { keep(); draw(); };
    const L = lists.in(), i = L.indexOf(p);
    const move = (d) => { const q = L[i + d]; if (!q) return; const a = l.pages.indexOf(p), b = l.pages.indexOf(q); l.pages.splice(a, 1); l.pages.splice(b, 0, p); keep(); draw(); announce(`Now page ${i + d + 1} of ${L.length}`); };
    const title = h('input.field', { id: 'title', value: label(p), maxlength: 200, onchange: () => { p.title = title.value.trim() || p.title; keep(); drawStrip(); } });
    const note = h('textarea.field', { id: 'note', rows: 2, maxlength: 1000, placeholder: 'Optional', onchange: () => { p.note = note.value.trim(); keep(); } });
    note.value = p.note || '';
    const near = p.kind === 'erased' ? 'These notes were wiped off later. This is how they looked before.' : '';
    panel.replaceChildren(...[
      h('h2', { style: 'font-size:1.9rem' }, p.include ? `Page ${i + 1} of ${L.length}` : 'Left out'),
      h('p.soft', p.seconds ? `On screen for ${clock(p.seconds)}, from ${clock(p.t)}` : `At ${clock(p.t)} in the video`, near ? h('br') : null, near),
      !p.include && p.reason ? h('p.note', p.reason === 'Left out by you' ? 'You left this page out.' : `Boardlift left this out: ${p.reason[0].toLowerCase() + p.reason.slice(1)}.`) : null,
      p.include && doubtful(p) ? h('div.note', h('b', 'Have a look at this one'), h('p.small', 'Something stayed covered for the whole video. Compare it with the video, and type what\'s missing below.'), h('div.row', { style: 'margin-top:8px' }, h('button.btn', { type: 'button', onclick: () => { view = 'compare'; draw(); } }, 'Compare'), h('button.btn', { type: 'button', onclick: () => { p.ok = true; const rest = lists.check(); if (tab === 'check' && rest.length) now = rest[0]; else if (tab === 'check') tab = 'in'; change(); toast(rest.length ? `${plural(rest.length, 'page')} left to check` : 'All pages checked'); } }, 'Looks fine'))) : null,
      h('div', h('label', { for: 'title', style: 'font-weight:650' }, 'Title'), title),
      h('div', h('label', { for: 'note', style: 'font-weight:650' }, 'Note under the page'), note),
      h('div.row', { style: 'gap:10px' },
        p.include ? h('button.btn', { type: 'button', onclick: () => { p.include = false; p.reason = 'Left out by you'; const rest = lists[tab](); now = rest[Math.min(i, rest.length - 1)] || rest[0] || null; change(); toast('Left out', { text: 'Undo', run: () => { p.include = true; p.reason = ''; now = p; tab = 'in'; change(); } }); } }, 'Leave out')
          : h('button.btn', { type: 'button', onclick: () => { p.include = true; p.reason = ''; tab = 'in'; now = p; change(); toast('Back in the PDF'); } }, 'Put it back in'),
        h('button.btn', { type: 'button', onclick: () => crop(p).then((c) => { if (c !== undefined) { p.crop = c; change(); } }) }, p.crop ? 'Change crop' : 'Crop'),
        p.include && L.length > 1 ? [h('button.btn', { type: 'button', disabled: i === 0, onclick: () => move(-1) }, 'Move earlier'), h('button.btn', { type: 'button', disabled: i === L.length - 1, onclick: () => move(1) }, 'Move later')] : null),
    ].filter(Boolean));
  }

  /** Four sliders instead of tiny handles: they work with a finger, a mouse and a keyboard alike. */
  async function crop(p) {
    let c = [...(p.crop || [0, 0, 1, 1])];
    const u = await url(p.file), frame = h('div'), box = h('div.cropper', { style: `aspect-ratio:${p.w}/${p.h};max-height:46vh;margin:0 auto;max-width:100%` }, h('img', { src: u, alt: '', style: 'height:100%' }), frame);
    const put = () => { Object.assign(frame.style, { left: c[0] * 100 + '%', top: c[1] * 100 + '%', width: (c[2] - c[0]) * 100 + '%', height: (c[3] - c[1]) * 100 + '%' }); };
    const one = (t, k, from, to, get, set) => h('label', h('span.small', { style: 'font-weight:650' }, t), h('input', { type: 'range', min: from, max: to, value: String(get()), oninput: (e) => { set(+e.target.value / 100); put(); }, 'aria-valuetext': `${t}` }));
    put();
    const a = await ask({ wide: true, title: 'Crop this page', body: [box, h('div.sliders', one('Cut from the left', 0, 0, 45, () => c[0] * 100, (v) => { c[0] = v; }), one('Cut from the right', 2, 0, 45, () => (1 - c[2]) * 100, (v) => { c[2] = 1 - v; }), one('Cut from the top', 1, 0, 45, () => c[1] * 100, (v) => { c[1] = v; }), one('Cut from the bottom', 3, 0, 45, () => (1 - c[3]) * 100, (v) => { c[3] = 1 - v; }))],
      buttons: [{ text: 'Use this', value: 'ok', main: true }, { text: 'Whole page', value: 'all' }, { text: 'Cancel', value: '' }] });
    if (!a) return undefined;
    return a === 'all' || c.every((x, i) => x === [0, 0, 1, 1][i]) ? null : c;
  }

  function keys(e) {
    if (e.target.closest('input:not([type=range]),textarea,video,dialog') || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.target.matches('input[type=range]') && /^Arrow/.test(e.key)) return;
    if (e.key === 'ArrowLeft') { e.preventDefault(); step(-1); } else if (e.key === 'ArrowRight') { e.preventDefault(); step(1); }
  }
  await draw();
  const n = lists.check().length;
  if (n) toast(`${plural(n, 'page')} to check`, { text: 'Show', run: () => { tab = 'check'; view = 'page'; draw(); } });
  return () => { alive = false; document.removeEventListener('keydown', keys); flush(); urls.forEach((u) => u && URL.revokeObjectURL(u)); if (video) URL.revokeObjectURL(video); };
}
