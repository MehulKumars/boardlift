// Start page, progress page and routing. Plain modules, no build step.
import { $, $$, app, api, post, esc, clock, plural, toast, hush, fail, ask, saved, keep } from './kit.js';
import { review } from './review.js';

const STAGES = [['download', 'Getting the video'], ['read', 'Reading the video'], ['model', 'Getting the presenter model'], ['slides', 'Finding the slides'], ['clean', 'Removing the presenter'], ['match', 'Matching repeated slides'], ['stitch', 'Putting the boards together'], ['recover', 'Recovering hidden text'], ['erased', 'Looking for erased notes'], ['finish', 'Naming and sorting pages']];
// share of the total time, measured on an 8-hour lecture
const WEIGHT = { download: 18, read: 6, model: 1, slides: 11, clean: 11, match: 12, stitch: 17, recover: 16, erased: 6, finish: 2 };
const BUSY = ['working', 'queued', 'paused', 'new'];
const LOGO = '<button class="logo" data-home aria-label="Boardlift, all lectures">Board<em>lift</em></button>';
const opts = saved('options', { presenter: true, recover: true, erased: true, detail: 'balanced', gentle: false });
let view = null;

// ---- live events. After a lost connection the view reloads, because events may have been missed
let first = true;
const es = new EventSource('/api/events');
es.onmessage = e => view?.event?.(JSON.parse(e.data));
es.onopen = () => { if (!first) view?.reload?.(); first = false; };

async function route() {
  const id = decodeURIComponent(location.hash.slice(2));
  view?.leave?.();
  view = null;
  $$('dialog').forEach(d => d.remove());
  if (!id) { view = home(); return; }
  hush();
  try {
    const p = await api('/api/projects/' + id);
    const draw = BUSY.includes(p.status) ? working : p.list.length ? review : stopped;
    view = draw(p, { LOGO, go, route, remove, opts });
  } catch (e) { fail(e); location.hash = ''; }
}
function go(id) {
  const h = id ? '#/' + encodeURIComponent(id) : '#/';
  if (location.hash === h) route(); else location.hash = h;
}
addEventListener('hashchange', route);
document.addEventListener('click', e => { if (e.target.closest('[data-home]')) go(''); });

async function remove(p) {
  const ok = await ask('Delete this lecture?', `"${p.title}" with its pages, PDF and downloaded video will be deleted. A video file you chose yourself stays where it is.`, 'Delete');
  if (ok) api('/api/projects/' + p.id, { method: 'DELETE' }).then(() => go('')).catch(fail);
}

// ================================================================ start page
function home() {
  const checks = [['presenter', 'Remove the presenter', 'Fills the area behind them from other moments'], ['erased', 'Keep erased notes', 'Adds examples that were wiped off again'], ['gentle', 'Go easy on this PC', 'Slower, but video calls stay smooth']];
  const says = { fast: 'Skips the search for covered text. Good for screen recordings.', balanced: 'Right for most lectures.', thorough: 'Looks for covered text much longer.' };
  document.title = 'Boardlift';
  app.innerHTML = `<main class="home"><div><header>${LOGO}</header><div id="warn"></div>
  <section class="start"><div><h1>Everything the teacher wrote, as a PDF</h1><p class="lead">Paste a lecture link or drop a video. Boardlift finds every slide and board, removes the person in front and puts the pages in order.</p>
  <form class="ask"><input type="text" name="src" aria-label="Link to a video" placeholder="Paste a YouTube link" autocomplete="off" spellcheck="false" autofocus><button class="btn go">Make pages</button></form>
  <button class="drop" type="button"><span><b>Choose a video</b> or drop it anywhere here<br><span class="faint">MP4, MKV, WebM, MOV and more</span></span></button><input type="file" accept="video/*,.mkv,.flv,.ts" hidden></div>
  <aside class="opts"><h3>Settings</h3><div class="seg" role="group" aria-label="Detail">${['fast', 'balanced', 'thorough'].map(k => `<button type="button" data-detail="${k}">${k[0].toUpperCase() + k.slice(1)}</button>`).join('')}</div>
  <p class="faint" id="says" style="font-size:13px;margin:8px 0 6px"></p>${checks.map(([k, t, s]) => `<label class="check"><input type="checkbox" data-opt="${k}" ${opts[k] ? 'checked' : ''}><span>${t}<small>${s}</small></span></label>`).join('')}</aside></section>
  <section class="recent" hidden><h2>Your lectures</h2><div class="shelf"></div></section></div></main>`;
  const root = $('.home'), file = $('input[type=file]'), src = $('[name=src]'), drop = $('.drop'), dropHtml = drop.innerHTML;

  const detail = () => { $('#says').textContent = says[opts.detail]; $$('[data-detail]').forEach(b => b.setAttribute('aria-pressed', b.dataset.detail === opts.detail)); };
  detail();
  $('.opts').onclick = e => { const b = e.target.closest('[data-detail]'); if (b) { opts.detail = b.dataset.detail; keep('options', opts); detail(); } };
  $('.opts').onchange = e => { const k = e.target.dataset.opt; if (k) { opts[k] = e.target.checked; keep('options', opts); } };

  const start = async source => { try { go((await post('/api/projects', { source, options: opts })).id); } catch (e) { fail(e); } };
  $('.ask').onsubmit = e => { e.preventDefault(); if (src.value.trim()) start(src.value); else src.focus(); };
  drop.onclick = async () => {
    const pick = window.pywebview?.api?.pick;  // the desktop window can hand over a path, no copy needed
    if (!pick) return file.click();
    const p = await pick();
    if (p) start(p);
  };
  file.onchange = () => file.files[0] && send(file.files[0]);
  root.ondragover = e => { e.preventDefault(); root.classList.add('over'); };
  root.ondragleave = e => { if (!root.contains(e.relatedTarget)) root.classList.remove('over'); };
  root.ondrop = e => {
    e.preventDefault();
    root.classList.remove('over');
    const f = e.dataTransfer.files[0], t = e.dataTransfer.getData('text');
    if (f) send(f); else if (t) start(t);
  };
  function send(f) {
    const x = new XMLHttpRequest();
    x.upload.onprogress = e => { drop.innerHTML = `<span><b>Copying ${esc(f.name)}</b><br>${Math.round(e.loaded / e.total * 100)} %</span>`; };
    x.onloadend = () => {
      let d = null;
      try { d = JSON.parse(x.responseText); } catch { /* the connection broke */ }
      if (x.status === 201) return go(d.id);
      drop.disabled = false;
      drop.innerHTML = dropHtml;
      toast(d?.error || 'The file couldn\'t be copied.');
    };
    x.open('PUT', '/api/upload?' + new URLSearchParams({ name: f.name, options: JSON.stringify(opts) }));
    drop.disabled = true;
    x.send(f);
  }

  async function shelf() {
    const L = await api('/api/projects').catch(() => []);
    if (!root.isConnected) return;
    $('.recent').hidden = !L.length;
    $('.shelf').innerHTML = L.map(p => {
      const run = BUSY.includes(p.status), v = run ? overall(p.progress) : 0;
      const say = run ? { queued: 'Waiting', paused: 'Paused' }[p.status] || `Working, ${Math.round(v * 100)} %` : p.status === 'done' ? `${plural(p.pages, 'page')} from ${clock(p.duration)}` : p.status === 'failed' ? 'Didn\'t work' : 'Stopped';
      return `<button class="proj" data-id="${esc(p.id)}"><span class="pic">${p.cover ? `<img src="/files/${esc(p.id)}/${esc(p.cover.replace('.jpg', '.thumb.jpg'))}" alt="" loading="lazy">` : esc(say)}${run ? `<span class="bar"><i style="transform:scaleX(${v})"></i></span>` : ''}</span><b>${esc(p.title)}</b><small>${esc(say)}</small></button>`;
    }).join('');
  }
  $('.shelf').onclick = e => { const b = e.target.closest('[data-id]'); if (b) go(b.dataset.id); };
  shelf();
  api('/api/info').then(i => {
    const w = !i.ffmpeg ? 'ffmpeg is missing, so videos can\'t be read. Install Boardlift again, or install ffmpeg.' : i.freeGb < 6 ? `Only ${i.freeGb} GB are free. A long lecture needs about 6 GB while it is processed.` : '';
    if (w && $('#warn')) $('#warn').innerHTML = `<p class="warn">${esc(w)}</p>`;
  }).catch(() => {});
  let t = 0;
  return { reload: shelf, event: () => { t ||= setTimeout(() => { t = 0; shelf(); }, 900); } };
}

// ================================================================ progress page
function overall(s) {
  if (!s?.stage) return 0;
  let done = 0, all = 0;
  for (const [k] of STAGES) {
    all += WEIGHT[k];
    if (s.done.includes(k)) done += WEIGHT[k];
    else if (k === s.stage) done += WEIGHT[k] * (s.value || 0);
  }
  return Math.max(0.005, done / all);
}

function working(p) {
  const s = { stage: '', value: 0, detail: '', count: 0, done: [], ...p.progress }, seen = new Set();
  let paused = p.status === 'paused', queued = p.status === 'queued';
  document.title = p.title + ' – Boardlift';
  app.innerHTML = `<main class="frame"><div class="top">${LOGO}<span class="name">${esc(p.title)}</span></div>
  <div class="work"><div class="in"><h1></h1><p class="soft" id="sub"></p><div class="bar" role="progressbar" aria-label="Progress" aria-valuemin="0" aria-valuemax="100"><i></i></div><div class="line num"><span id="det"></span><span id="pct"></span></div>
  <ol class="steps"></ol><div class="acts"><button class="btn" id="pause"></button><button class="btn plain" id="stop">Stop</button><label class="check"><input type="checkbox" id="gentle" ${p.options.gentle ? 'checked' : ''}><span>Go easy on this PC</span></label></div></div></div>
  <div class="film"><div class="fbar"><h3 id="found">Pages appear here</h3></div><div class="strip"></div></div></main>`;
  const t0 = performance.now(), v0 = overall(s);

  function draw() {
    const v = overall(s), gone = (performance.now() - t0) / 1000;
    const left = v - v0 > 0.04 && !paused ? gone / (v - v0) * (1 - v) : 0;
    $('.work h1').textContent = queued ? 'Waiting for the lecture before this one' : paused ? 'Paused' : STAGES.find(x => x[0] === s.stage)?.[1] || 'Starting';
    $('#sub').textContent = paused ? 'Nothing is running, the PC is all yours.' : left > 50 ? `About ${left > 5400 ? (left / 3600).toFixed(1) + ' hours' : Math.max(1, Math.round(left / 60)) + ' min'} left. You can do something else meanwhile.` : 'You can do something else meanwhile.';
    $('.bar i').style.transform = `scaleX(${v})`;
    $('.bar').setAttribute('aria-valuenow', Math.round(v * 100));
    $('#pct').textContent = Math.round(v * 100) + ' %';
    $('#det').textContent = s.detail || '';
    $('#pause').textContent = paused ? 'Go on' : 'Pause';
    $('#pause').disabled = queued;
    $('.steps').innerHTML = STAGES.filter(([k]) => k !== 'download' || !p.local).map(([k, t]) => `<li class="${s.done.includes(k) ? 'ok' : k === s.stage ? 'on' : ''}">${t}</li>`).join('');
  }
  draw();
  $('#pause').onclick = () => post(`/api/projects/${p.id}/do/${paused ? 'resume' : 'pause'}`).catch(fail);
  $('#stop').onclick = () => post(`/api/projects/${p.id}/do/cancel`).catch(fail);
  $('#gentle').onchange = e => post(`/api/projects/${p.id}/do/gentle`, { on: e.target.checked }).catch(fail);

  function arrive(e) {
    $('#found').textContent = plural(e.count, 'page') + ' so far';
    if (seen.has(e.page)) return;
    seen.add(e.page);
    $('.strip').insertAdjacentHTML('beforeend', `<div class="cell new"><span class="pic"><img src="/files/${esc(p.id)}/${esc(e.page)}.thumb.jpg" alt=""></span><span class="cap"><span>${e.erased ? 'Erased notes' : 'Page'}</span><span class="num">${clock(e.t)}</span></span></div>`);
    $('.strip').scrollLeft = 1e6;
  }
  return {
    reload: route,
    event(e) {
      if (e.project !== p.id) return;
      if (e.type === 'stage') {
        queued = false;
        if (s.stage && s.stage !== e.stage) s.done.push(s.stage);
        Object.assign(s, { stage: e.stage, value: 0, detail: e.detail || '' });
      } else if (e.type === 'progress') Object.assign(s, { value: e.value, detail: e.detail || '' });
      else if (e.type === 'meta' && e.title) { $('.name').textContent = e.title; document.title = e.title + ' – Boardlift'; }
      else if (e.type === 'warn') toast(e.text);
      else if (e.type === 'page') arrive(e);
      else if (e.type === 'status') {
        if (['done', 'failed', 'cancelled'].includes(e.status)) return route();
        paused = e.status === 'paused';
        queued = false;
      }
      draw();
    },
  };
}

function stopped(p) {
  document.title = p.title + ' – Boardlift';
  app.innerHTML = `<main class="frame"><div class="top">${LOGO}<span class="name">${esc(p.title)}</span></div><div class="work"><div class="in"><h1>${p.status === 'failed' ? 'This one didn\'t work' : 'Stopped'}</h1><p class="soft" style="margin:8px 0 24px">${esc(p.error || 'The pages weren\'t finished. A downloaded video is kept, so starting again is quicker.')}</p><div class="acts"><button class="btn go" id="again">Try again</button><button class="btn plain" id="del">Delete</button></div></div></div><div></div></main>`;
  $('#again').onclick = () => post(`/api/projects/${p.id}/do/retry`, { options: p.options }).then(route).catch(fail);
  $('#del').onclick = () => remove(p);
  return {};
}

route();
