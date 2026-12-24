// The light table: one big page, details on the right, filmstrip below.
import { $, $$, app, api, post, esc, clock, plural, bytes, icon, themeButton, toast, fail, ask, dialog, saved, keep } from './kit.js';

const PDF = { paper: 'a4', per_page: 1, cover: true, contents: true, times: true, notes: true, search: true, quality: 'normal' };
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

export function review(p, { LOGO, route, remove, opts }) {
  let cur = null, filter = 'in', mode = 'page', cut = 50, cropping = null, drag = null;
  const F = { in: ['In the PDF', x => x.include], check: ['To check', x => x.include && !x.checked && !x.note], out: ['Left out', x => !x.include] };
  const shown = () => p.list.filter(F[filter][1]);
  const at = () => p.list.find(x => x.id === cur);
  const url = (x, k = '') => `/files/${encodeURIComponent(p.id)}/${x.file.replace('.jpg', k + '.jpg')}`;
  document.title = p.title + ' – Boardlift';
  app.innerHTML = `<main class="frame"><div class="top">${LOGO}<span class="name" contenteditable="plaintext-only" spellcheck="false" role="textbox" aria-label="Title of the lecture">${esc(p.title)}</span>
  <span class="push"></span>${themeButton()}<button class="btn icon plain" id="more" aria-label="More">${icon.more}</button><button class="btn go" id="export">Export PDF</button></div>
  <div class="rev"><section class="stage" aria-label="Page"><div class="seg modes" role="group" aria-label="Show">${[['page', 'Page'], ['split', 'Compare'], ['video', 'Video']].map(([k, t]) => `<button data-mode="${k}">${t}</button>`).join('')}</div></section><aside class="side"></aside></div>
  <div class="film"><div class="fbar"></div><div class="strip" role="listbox" aria-label="Pages" aria-orientation="horizontal"></div></div></main>`;
  const stage = $('.stage'), side = $('.side'), strip = $('.strip');

  // ---- saving: edits show at once and are stored one after the other in the background
  let chain = Promise.resolve();
  const save = body => {
    chain = chain.then(() => api('/api/projects/' + p.id, { method: 'PATCH', body })).catch(async e => {
      fail(e);
      p.list = (await api('/api/projects/' + p.id)).list;
      all();
    });
    return chain;
  };
  function edit(x, d, undo) {
    const old = Object.fromEntries(Object.keys(d).map(k => [k, x[k]]));
    Object.assign(x, d);
    save({ pages: { [x.id]: d } });
    if (undo) toast(undo, 'Undo', () => { Object.assign(x, old); save({ pages: { [x.id]: old } }); filter = x.include ? 'in' : 'out'; cur = x.id; all(); });
  }

  // ---- filmstrip
  function bar() {
    $('.fbar').innerHTML = Object.entries(F).map(([k, [t, f]]) => {
      const n = p.list.filter(f).length;
      return k === 'check' && !n && filter !== k ? '' : `<button class="chip" data-f="${k}" aria-pressed="${k === filter}">${t}<span>${n}</span></button>`;
    }).join('') + `<span class="range num">Lecture length ${clock(p.duration)}</span>`;
  }
  function cells() {
    const L = shown();
    strip.innerHTML = L.length ? L.map(x => `<button class="cell ${x.include ? '' : 'off'}" role="option" data-id="${x.id}" aria-selected="${x.id === cur}" draggable="${filter === 'in'}" tabindex="${x.id === cur ? 0 : -1}"><span class="pic"><img src="${url(x, '.thumb')}" alt="" loading="lazy" draggable="false"></span>${x.kind === 'erased' ? '<span class="tag era">Erased</span>' : F.check[1](x) ? '<span class="tag look">To check</span>' : ''}<span class="cap"><span>${esc(x.title)}</span><span class="num">${clock(x.t)}</span></span></button>`).join('')
      : `<p class="empty">${{ check: 'Nothing left to check.', out: 'Nothing is left out.', in: 'Every page is left out.' }[filter]}</p>`;
    $('[aria-selected=true]', strip)?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }
  function select(id) {
    if (cropping) return;
    const L = shown(), from = L.findIndex(x => x.id === cur), to = L.findIndex(x => x.id === id);
    cur = id;
    for (const c of $$('.cell', strip)) {
      const on = c.dataset.id === id;
      c.setAttribute('aria-selected', on);
      c.tabIndex = on ? 0 : -1;
      if (on) c.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }
    page(from < 0 || from === to ? '' : to > from ? 'in-r' : 'in-l');
  }
  function step(d) {
    const L = shown(), n = L[clamp(L.findIndex(x => x.id === cur) + d, 0, L.length - 1)];
    if (n && n.id !== cur) select(n.id);
  }
  const all = () => { bar(); cells(); page(); };

  // ---- the page itself
  function fit() {
    const x = at(), sh = $('.sheet', stage);
    if (!x || !sh) return;
    const cropped = x.crop && !cropping && mode === 'page', c = cropped ? x.crop : [0, 0, 1, 1], st = getComputedStyle(stage);
    const W = stage.clientWidth - parseFloat(st.paddingLeft) * 2, H = stage.clientHeight - parseFloat(st.paddingTop) * 2;
    const cw = c[2] - c[0], ch = c[3] - c[1], z = Math.min(W / (x.w * cw), H / (x.h * ch), 1.6);
    Object.assign(sh.style, { width: x.w * cw * z + 'px', height: x.h * ch * z + 'px', overflow: cropped ? 'hidden' : '' });
    for (const i of $$('img', sh)) Object.assign(i.style, { width: 100 / cw + '%', height: 100 / ch + '%', left: -100 * c[0] / cw + '%', top: -100 * c[1] / ch + '%' });
  }
  // the picture from the video always lies on top of the page; `--cut` says from where on it can be seen
  const line = () => ({ page: 100, split: cut, video: 0 })[mode];
  function show(m) {
    mode = m;
    const x = at(), sh = $('.sheet', stage);
    if (!x || !sh) return;
    sh.dataset.show = m;
    sh.style.setProperty('--cut', line() + '%');
    $('.knob', sh).tabIndex = m === 'split' ? 0 : -1;
    $$('.modes button', stage).forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === m));
    $$('.spot', sh).forEach(s => { s.hidden = m !== 'page'; });
    fit();
  }
  function page(motion = '') {
    const x = at(), L = shown(), i = L.indexOf(x), modes = $('.modes', stage);
    $$(':scope>:not(.modes)', stage).forEach(e => e.remove());
    modes.hidden = !x;
    if (!x) {
      side.innerHTML = '<p class="soft">Choose a page below.</p>';
      return;
    }
    stage.classList.toggle('out', !x.include);
    const spots = !x.crop && !cropping && F.check[1](x) ? x.spots.map(s => `<span class="spot" style="left:${s[0] * 100}%;top:${s[1] * 100}%;width:${(s[2] - s[0]) * 100}%;height:${(s[3] - s[1]) * 100}%"></span>`).join('') : '';
    modes.insertAdjacentHTML('afterend', `<div class="sheet ${motion}" data-show="${mode}" style="--cut:${line()}%;view-transition-name:page"><img src="${url(x)}" alt="${esc(x.title)}" draggable="false"><img class="raw" src="${url(x, '.raw')}" alt="" draggable="false">
    <button class="knob" role="slider" aria-label="Compare page and video" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(cut)}"></button><span class="side-tag tag" style="left:10px">Page</span><span class="side-tag tag" style="right:10px">Video</span>${spots}</div>
    <button class="nav l" aria-label="Previous page" ${i <= 0 ? 'disabled' : ''}>${icon.left}</button><button class="nav r" aria-label="Next page" ${i >= L.length - 1 ? 'disabled' : ''}>${icon.right}</button>`);
    show(mode);
    details(x);
    // load the neighbours ahead, so stepping through pages feels instant
    for (const n of [L[i + 1], L[i - 1]]) if (n) new Image().src = url(n);
  }
  function details(x) {
    const v = x.visits.map(a => `${clock(a[0])} to ${clock(a[1])}`), facts = [];
    if (!x.include) facts.push(['', 'off', 'Left out', x.reason]);
    if (x.kind === 'erased') facts.push(['red', 'eraser', 'Wiped off later', 'This is how the board looked before the teacher erased it.']);
    else if (!x.checked) facts.push(['amber', 'alert', 'Some text may be covered', 'The presenter never moved away from the marked spot. Compare with the video and add a note if something is missing.']);
    else if (x.recovered) facts.push(['green', 'check', 'Covered text recovered', 'Taken from moments when the presenter moved aside.']);
    else facts.push(['green', 'check', 'Nothing covered', x.views > 1 ? `Put together from ${x.views} views of this board.` : 'Taken from one view of this board.']);
    if (x.visits.length > 1) facts.push(['blue', 'time', `Shown ${x.visits.length} times`, v.slice(0, 5).join(', ') + (v.length > 5 ? ' and more' : '')]);
    side.innerHTML = `<div><textarea class="ttl" rows="1" aria-label="Page title" maxlength="200">${esc(x.title)}</textarea><p class="soft num" style="margin-top:6px">${x.kind === 'erased' ? 'At ' + clock(x.t) : `On screen for ${clock(x.seconds)}, from ${clock(x.t)}`}${x.link ? ` <a class="link" href="${esc(x.link)}" target="_blank" rel="noopener">Watch</a>` : ''}</p></div>
    <div class="facts">${facts.map(([c, i, t, d]) => `<div class="fact" style="--c:var(--${c || 'soft'});--w:var(--${c ? c + '-wash' : 'sunk'})"><i>${icon[i]}</i><div><b>${esc(t)}</b><p>${esc(d)}</p></div></div>`).join('')}</div>
    <label class="memo">Note under the page<textarea id="note" rows="2" maxlength="1000" placeholder="${x.checked ? 'Optional' : 'What does the covered part say?'}">${esc(x.note)}</textarea></label>
    <div class="tools"><button class="tool" id="crop">${icon.crop}${x.crop ? 'Change crop' : 'Crop'}</button><button class="tool" id="inc">${x.include ? icon.off + 'Leave out' : icon.on + 'Put back'}</button></div>
    <p class="keys"><kbd>←</kbd> <kbd>→</kbd> pages &nbsp; <kbd>C</kbd> compare &nbsp; <kbd>V</kbd> video<br><kbd>Del</kbd> leave out &nbsp; <kbd>Alt</kbd> <kbd>←</kbd> <kbd>→</kbd> move</p>`;
  }
  function toggle() {
    const x = at(), i = shown().indexOf(x);
    if (!x) return;
    edit(x, { include: !x.include }, x.include ? 'Left out of the PDF' : 'Back in the PDF');
    x.reason = x.include ? '' : 'Left out by you';
    const n = shown();
    cur = (n[i] || n[i - 1])?.id || null;
    all();
  }

  // ---- crop
  function crop() {
    const x = at();
    mode = 'page';
    cropping = [...(x.crop || [0, 0, 1, 1])];
    page();
    const sh = $('.sheet', stage);
    sh.insertAdjacentHTML('beforeend', '<div class="cropwrap"><div class="cropbox"><i data-h="nw"></i><i data-h="ne"></i><i data-h="sw"></i><i data-h="se"></i></div></div>');
    stage.insertAdjacentHTML('beforeend', `<div class="cropbar"><button class="btn plain" data-c="no">Cancel</button>${x.crop ? '<button class="btn" data-c="reset">Whole page</button>' : ''}<button class="btn go" data-c="ok">Crop</button></div>`);
    const box = $('.cropbox', sh), put = () => { const c = cropping; Object.assign(box.style, { left: c[0] * 100 + '%', top: c[1] * 100 + '%', width: (c[2] - c[0]) * 100 + '%', height: (c[3] - c[1]) * 100 + '%' }); };
    put();
    box.onpointerdown = e => {
      const h = e.target.dataset.h, r = sh.getBoundingClientRect(), s = [...cropping], X = e.clientX, Y = e.clientY;
      box.setPointerCapture(e.pointerId);
      box.onpointermove = m => {
        const dx = (m.clientX - X) / r.width, dy = (m.clientY - Y) / r.height, c = [...s];
        if (!h) {
          const a = clamp(dx, -s[0], 1 - s[2]), b = clamp(dy, -s[1], 1 - s[3]);
          cropping = [s[0] + a, s[1] + b, s[2] + a, s[3] + b];
          return put();
        }
        if (h[1] === 'w') c[0] = clamp(s[0] + dx, 0, s[2] - 0.05); else c[2] = clamp(s[2] + dx, s[0] + 0.05, 1);
        if (h[0] === 'n') c[1] = clamp(s[1] + dy, 0, s[3] - 0.05); else c[3] = clamp(s[3] + dy, s[1] + 0.05, 1);
        cropping = c;
        put();
      };
      box.onpointerup = () => { box.onpointermove = null; };
    };
  }
  function endCrop(how) {
    const x = at(), c = cropping;
    cropping = null;
    if (how === 'ok') edit(x, { crop: c[0] < 0.005 && c[1] < 0.005 && c[2] > 0.995 && c[3] > 0.995 ? null : c }, 'Page cropped');
    if (how === 'reset') edit(x, { crop: null }, 'Whole page is back');
    page();
  }

  // ---- mouse
  $('.fbar').onclick = e => {
    const b = e.target.closest('[data-f]');
    if (!b || cropping) return;
    filter = b.dataset.f;
    const L = shown();
    if (!L.some(x => x.id === cur)) cur = L[0]?.id || null;
    all();
  };
  strip.onclick = e => { const b = e.target.closest('.cell'); if (b) select(b.dataset.id); };
  strip.addEventListener('wheel', e => { if (!e.deltaX && e.deltaY) { strip.scrollLeft += e.deltaY; e.preventDefault(); } }, { passive: false });
  stage.onclick = e => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.mode) { if (!cropping) show(b.dataset.mode); } else if (b.classList.contains('l')) step(-1);
    else if (b.classList.contains('r')) step(1);
    else if (b.dataset.c) endCrop(b.dataset.c);
  };
  stage.onpointerdown = e => {
    const sh = e.target.closest('.sheet');
    if (mode !== 'split' || !sh) return;
    const r = sh.getBoundingClientRect(), move = m => slide((m.clientX - r.left) / r.width * 100);
    sh.classList.add('live');  // no easing while the pointer leads
    move(e);
    stage.setPointerCapture(e.pointerId);
    stage.onpointermove = move;
    stage.onpointerup = stage.onpointercancel = () => { stage.onpointermove = null; sh.classList.remove('live'); };
  };
  const slide = v => { cut = clamp(v, 0, 100); $('.sheet', stage).style.setProperty('--cut', cut + '%'); $('.knob', stage).setAttribute('aria-valuenow', Math.round(cut)); };
  side.onclick = e => {
    const id = e.target.closest('.tool')?.id;
    if (cropping) return;
    if (id === 'crop') crop(); else if (id === 'inc') toggle();
  };
  side.onchange = e => {
    const x = at(), v = e.target.value.trim();
    if (e.target.id === 'note') { edit(x, { note: v }); bar(); cells(); } else if (v) { edit(x, { title: v.replace(/\s+/g, ' ') }); cells(); } else e.target.value = x.title;
  };
  side.onkeydown = e => { if (e.key === 'Enter' && e.target.classList.contains('ttl')) { e.preventDefault(); e.target.blur(); } };
  const name = $('.name');
  name.onblur = () => { const v = name.textContent.trim(); if (v && v !== p.title) { p.title = v; save({ title: v }); } else name.textContent = p.title; };
  name.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); name.blur(); } };

  // ---- order
  const unmark = () => $$('.drag,.before', strip).forEach(c => c.classList.remove('drag', 'before'));
  strip.ondragstart = e => { const c = e.target.closest('.cell'); drag = c.dataset.id; c.classList.add('drag'); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/x-page', drag); };
  strip.ondragover = e => {
    if (!drag) return;
    e.preventDefault();
    $('.before', strip)?.classList.remove('before');
    e.target.closest('.cell')?.classList.add('before');
    const r = strip.getBoundingClientRect();
    if (e.clientX < r.left + 60) strip.scrollLeft -= 14; else if (e.clientX > r.right - 60) strip.scrollLeft += 14;
  };
  strip.ondrop = e => { e.preventDefault(); const to = e.target.closest('.cell')?.dataset.id; if (drag && to !== drag) move(drag, to); };
  strip.ondragend = () => { drag = null; unmark(); };
  function move(id, before) {
    const old = p.list.map(x => x.id), [x] = p.list.splice(old.indexOf(id), 1);
    p.list.splice(before ? p.list.findIndex(y => y.id === before) : p.list.length, 0, x);
    save({ order: p.list.map(y => y.id) });
    cur = id;
    all();
    toast('Page moved', 'Undo', () => { p.list.sort((a, b) => old.indexOf(a.id) - old.indexOf(b.id)); save({ order: old }); all(); });
  }

  // ---- keyboard
  const key = e => {
    if ($('dialog') || e.target.matches('input,textarea,[contenteditable]') || e.ctrlKey || e.metaKey) return;
    if (cropping) { if (e.key === 'Escape') endCrop('no'); else if (e.key === 'Enter') endCrop('ok'); return; }
    const L = shown(), i = L.findIndex(x => x.id === cur), back = e.key === 'ArrowLeft', side_ = back || e.key === 'ArrowRight';
    if (side_ && e.target.matches('.knob')) { e.preventDefault(); return slide(cut + (back ? -3 : 3)); }
    if (side_ && e.altKey) { e.preventDefault(); if (filter === 'in' && (back ? i > 0 : i < L.length - 1)) move(cur, (back ? L[i - 1] : L[i + 2])?.id); return; }
    const flip = m => show(mode === m ? 'page' : m);
    const act = { ArrowLeft: () => step(-1), ArrowRight: () => step(1), Home: () => step(-1e6), End: () => step(1e6), Delete: toggle, c: () => flip('split'), v: () => flip('video') }[e.key];
    if (act) { e.preventDefault(); act(); }
  };
  addEventListener('keydown', key);
  const ro = new ResizeObserver(fit);
  ro.observe(stage);

  $('#export').onclick = () => exporting(p, () => chain);
  $('#more').onclick = () => {
    const s = p.stats.seconds, d = dialog(`<div class="dlg"><h2>${esc(p.title)}</h2><p class="soft">${plural(p.list.filter(x => x.include).length, 'page')} from ${clock(p.duration)} of video${s ? `, done in ${s > 90 ? Math.round(s / 60) + ' min' : Math.round(s) + ' s'}` : ''}.${p.channel ? ` Lecture by ${esc(p.channel)}.` : ''}</p>
    <div class="tools"><button class="tool" data-a="folder">${icon.folder}Open folder</button>${p.url ? `<a class="tool" href="${esc(p.url)}" target="_blank" rel="noopener">${icon.play}Open video page</a>` : ''}<button class="tool" data-a="again">${icon.again}Run again</button><button class="tool" data-a="del">${icon.trash}Delete</button></div></div>`);
    d.addEventListener('click', async e => {
      const a = e.target.closest('[data-a]')?.dataset.a;
      if (!a) return;
      d.close();
      if (a === 'folder') post(`/api/projects/${p.id}/reveal`).catch(fail);
      else if (a === 'del') remove(p);
      else if (await ask('Run this lecture again?', 'It uses the settings from the start page. Your titles, notes and order for this lecture will be lost.', 'Run again')) post(`/api/projects/${p.id}/do/retry`, { options: opts }).then(route).catch(fail);
    });
  };

  cur = p.list.find(x => x.include)?.id;
  if (!cur) { filter = 'out'; cur = p.list[0]?.id; }
  all();
  if (p.stats.warning) toast(p.stats.warning);
  return {
    leave() { removeEventListener('keydown', key); ro.disconnect(); },
    event(e) { if (e.project === p.id && e.type === 'export' && $('#make')) $('#make').textContent = `Writing, ${Math.round(e.value * 100)} %`; },
  };
}

// ================================================================ export
const PAPERS = { a4: 841.89 / 595.28, letter: 792 / 612, screen: 960 / 540 };  // the same as in core/pdf.py

function exporting(p, ready) {
  const pdf = saved('pdf', PDF), inc = p.list.filter(x => x.include), left = inc.filter(x => !x.checked && !x.note).length;
  if (!inc.length) return toast('Every page is left out. Put at least one back first.');
  const pic = x => `/files/${encodeURIComponent(p.id)}/${x.file}`;
  const seg = (k, L) => `<div class="seg" role="group">${L.map(([v, t]) => `<button type="button" data-k="${k}" data-v="${v}" aria-pressed="${String(pdf[k]) === String(v)}">${t}</button>`).join('')}</div>`;
  const chk = (k, t) => `<label class="check"><input type="checkbox" data-p="${k}" ${pdf[k] ? 'checked' : ''}><span>${t}</span></label>`;
  const d = dialog(`<div class="exp"><div class="look-pane" aria-hidden="true"><div class="paper"></div></div><div class="dlg"><div><h2>Export ${plural(inc.length, 'page')}</h2><p class="soft" id="sheets" style="margin-top:5px"></p></div>
  <div class="field"><span>Paper</span>${seg('paper', [['a4', 'A4'], ['letter', 'Letter'], ['screen', 'Screen 16:9']])}</div>
  <div class="field"><span>Pages per sheet</span>${seg('per_page', [[1, '1'], [2, '2'], [4, '4']])}</div>
  <div class="field"><span>File size</span>${seg('quality', [['small', 'Small'], ['normal', 'Normal'], ['print', 'Best print']])}</div>
  <div class="two">${chk('cover', 'Cover')}${chk('contents', 'Contents')}${chk('times', p.url ? 'Times as links' : 'Times')}${chk('notes', 'Notes')}${p.stats.ocr === 'none' ? '' : chk('search', 'Searchable text')}</div>
  ${left ? `<p class="soft" style="font-size:14px">${plural(left, 'page')} may have covered text. The PDF says so under ${left === 1 ? 'that page' : 'those pages'}.</p>` : ''}
  <div class="acts"><button class="btn plain" data-x>Cancel</button><button class="btn go" id="make" autofocus>Make PDF</button></div></div></div>`);
  d.classList.add('wide');

  function preview() {
    const sheets = [];
    for (const x of inc) {  // like the PDF: several to a sheet, but never across a chapter
      const s = sheets.at(-1);
      if (s && s.length < pdf.per_page && s.at(-1).section === x.section) s.push(x); else sheets.push([x]);
    }
    const toc = pdf.contents && inc.filter(x => x.kind !== 'erased').length > 1, plus = [pdf.cover && 'a cover', toc && 'contents'].filter(Boolean).join(' and ');
    $('#sheets', d).textContent = `${plural(sheets.length, 'sheet')} of paper${plus ? `, plus ${plus}` : ''}.`;
    const first = sheets.find(s => s.length === pdf.per_page) || sheets[0], one = pdf.per_page === 1, more = sheets.length + pdf.cover + toc;
    const box = $('.paper', d);
    box.style.aspectRatio = PAPERS[pdf.paper];
    box.innerHTML = `${more > 2 ? '<div class="p back2"></div>' : ''}${more > 1 ? '<div class="p back1"></div>' : ''}<div class="p"><div class="body"><div class="hd"><span>${one ? esc(first[0].title) : ''}</span><span>${one && pdf.times ? clock(first[0].t) : ''}</span></div>
    <div class="slots n${pdf.per_page}">${first.map(x => `<div><img src="${pic(x)}" alt=""></div>`).join('')}</div></div></div>`;
  }
  preview();
  d.addEventListener('click', e => {
    const b = e.target.closest('[data-k]');
    if (e.target.closest('[data-x]')) return d.close();
    if (!b) return;
    const k = b.dataset.k;
    pdf[k] = k === 'per_page' ? Number(b.dataset.v) : b.dataset.v;
    keep('pdf', pdf);
    $$(`[data-k=${k}]`, d).forEach(q => q.setAttribute('aria-pressed', q === b));
    preview();
  });
  d.addEventListener('change', e => { const k = e.target.dataset.p; if (k) { pdf[k] = e.target.checked; keep('pdf', pdf); preview(); } });
  $('#make', d).onclick = async e => {
    e.target.disabled = true;
    e.target.textContent = 'Writing';
    try {
      await ready();
      const r = await post(`/api/projects/${p.id}/export`, pdf), copy = window.pywebview?.api?.save;
      if (!d.open) return toast('Your PDF is ready');
      d.classList.remove('wide');
      d.firstElementChild.outerHTML = `<div class="done-pane ready"><div class="stack">${[inc[2], inc[1], inc[0]].filter(Boolean).map(x => `<img src="${pic(x)}" alt="">`).join('')}</div><h2>Your PDF is ready</h2><p class="soft"><b>${esc(r.name)}</b><br>${plural(inc.length, 'page')}, ${bytes(r.size)}</p><div class="acts"><button class="btn" id="show">${icon.folder}Show in folder</button>${copy ? '<button class="btn go" id="copy">Save a copy</button>' : `<a class="btn go" href="${esc(r.url)}" download>Download</a>`}</div></div>`;
      $('#show', d).onclick = () => post(`/api/projects/${p.id}/reveal`, { name: r.name }).catch(fail);
      if (copy) $('#copy', d).onclick = async () => { if (await copy(r.path, r.name)) toast('Saved'); };
      $('.go', d).focus();
    } catch (x) { d.close(); fail(x); }
  };
}
