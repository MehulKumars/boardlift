// Start page, progress page and routing. Plain modules, no build step.
import { $, $$, app, api, post, esc, clock, plural, icon, marked, themeButton, toast, hush, fail, ask, saved, keep } from './kit.js';
import { demo, play } from './demo.js';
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

async function draw() {
  const id = decodeURIComponent(location.hash.slice(2));
  view?.leave?.();
  view = null;
  $$('dialog').forEach(d => d.remove());
  if (!id) { view = home(); return; }
  hush();
  try {
    const p = await api('/api/projects/' + id);
    const show = BUSY.includes(p.status) ? working : p.list.length ? review : stopped;
    view = show(p, { LOGO, go, route, remove, opts });
    const im = $('.sheet img');  // wait briefly for the first page, so the change of view has something to show
    if (im) await Promise.race([im.decode().catch(() => {}), new Promise(r => setTimeout(r, 350))]);
  } catch (e) { fail(e); location.hash = ''; }
}
const calm = matchMedia('(prefers-reduced-motion: reduce)');
let turning = Promise.resolve(), drawn = false;
function route() {
  if (!drawn || !document.startViewTransition || calm.matches || document.hidden) {  // nothing to turn from on the first page
    drawn = true;
    return (turning = turning.then(draw));
  }
  const t = document.startViewTransition(draw);
  t.ready.catch(() => {});  // skipped, because the next one has started
  t.finished.catch(() => {}).then(() => $$('[style*=view-transition-name]').forEach(x => { x.style.viewTransitionName = ''; }));
  return t.updateCallbackDone;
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
  const checks = [['presenter', 'Remove presenter', 'Fills in behind them'], ['erased', 'Keep erased notes', 'Adds wiped-off work'], ['gentle', 'Go easy on this PC', 'Slower, frees the PC']];
  const says = { fast: 'Skips the search for covered text. Good for screen recordings.', balanced: 'Right for most lectures.', thorough: 'Looks for covered text much longer.' };
  document.title = 'Boardlift';
  app.innerHTML = `<main class="home"><div><header>${LOGO}${themeButton()}</header><div id="warn"></div>
  <section class="start"><div><h1>Everything the teacher wrote, as a PDF</h1><p class="lead">Paste a lecture link or drop a video. Boardlift finds every slide and board, removes the person in front and puts the pages in order.</p>
  <div class="box"><form class="ask">${icon.link}<input type="text" name="src" aria-label="Link to a video" placeholder="Paste a YouTube link" autocomplete="off" spellcheck="false" autofocus><button class="btn go">Make pages</button></form>
  <button class="drop" type="button">${icon.film}<span><b>Choose a video</b> or drop it anywhere</span><span class="faint">MP4, MKV, WebM, MOV and more</span></button><input type="file" accept="video/*,.mkv,.flv,.ts" hidden></div>
  <section class="opts" aria-label="Settings"><div class="how"><div class="seg" role="group" aria-label="Detail">${['fast', 'balanced', 'thorough'].map(k => `<button type="button" data-detail="${k}">${k[0].toUpperCase() + k.slice(1)}</button>`).join('')}</div><p class="soft" id="says"></p></div>
  <div class="switches">${checks.map(([k, t, s]) => `<label class="check"><input type="checkbox" data-opt="${k}" ${opts[k] ? 'checked' : ''}><span>${t}<small>${s}</small></span></label>`).join('')}</div></section></div>${demo()}</section>
  <section class="recent" hidden><h2>Your lectures</h2><div class="shelf"></div></section></div></main>`;
  play(app);
  const root = $('.home'), file = $('input[type=file]'), src = $('[name=src]'), drop = $('.drop'), dropHtml = drop.innerHTML;

  const detail = () => { $('#says').textContent = says[opts.detail]; $$('[data-detail]').forEach(b => b.setAttribute('aria-pressed', b.dataset.detail === opts.detail)); };
  detail();
  $('.opts').onclick = e => { const b = e.target.closest('[data-detail]'); if (b) { opts.detail = b.dataset.detail; keep('options', opts); detail(); } };
  $('.opts').onchange = e => { const k = e.target.dataset.opt; if (k) { opts[k] = e.target.checked; keep('options', opts); } };

  // our website opens the app like this. The link is only filled in; starting is up to the person in front of the screen
  const given = new URLSearchParams(location.search).get('link');
  if (given && /^https?:\/\//i.test(given)) {
    src.value = given.slice(0, 2000);
    history.replaceState(null, '', location.pathname + location.hash);
    $('.ask .go').focus();
  }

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
    x.upload.onprogress = e => { drop.innerHTML = `${icon.film}<span><b>Copying ${esc(f.name)}</b></span><span class="faint num">${Math.round(e.loaded / e.total * 100)} %</span>`; };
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
      const more = p.status === 'done' && p.check ? `, ${p.check} to check` : '';
      return `<button class="proj" data-id="${esc(p.id)}"><span class="pic">${p.cover ? `<img src="/files/${esc(p.id)}/${esc(p.cover.replace('.jpg', '.thumb.jpg'))}" alt="" loading="lazy">` : `<span class="none">${esc(say)}</span>`}</span><b>${run ? marked(p.title, v) : esc(p.title)}</b><small class="num">${esc(say + more)}</small></button>`;
    }).join('');
  }
  $('.shelf').onclick = e => {
    const b = e.target.closest('[data-id]'), im = b && $('img', b);
    if (im) im.style.viewTransitionName = 'page';  // the cover grows into the first page
    if (b) go(b.dataset.id);
  };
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
  const s = { stage: '', value: 0, detail: '', count: 0, done: [], pages: [], ...p.progress }, seen = new Set();
  let paused = p.status === 'paused', queued = p.status === 'queued';
  document.title = p.title + ' – Boardlift';
  app.innerHTML = `<main class="frame"><div class="top">${LOGO}<span class="push"></span>${themeButton()}</div>
  <div class="work"><div class="in"><h1 class="name" role="progressbar" aria-label="Progress" aria-valuemin="0" aria-valuemax="100"></h1>
  <div class="now"><span class="pct num" id="pct"></span><div><b id="what"></b><p id="sub"></p></div></div>
  <ol class="steps"></ol><div class="acts"><button class="btn" id="pause"></button><button class="btn plain" id="stop">Stop</button><label class="check"><input type="checkbox" id="gentle" ${p.options.gentle ? 'checked' : ''}><span>Go easy on this PC</span></label></div></div>
  <section class="table" aria-label="Pages found so far"><h2 id="found"></h2><div class="pile"></div></section></div></main>`;
  const t0 = performance.now(), v0 = overall(s);
  const title = t => { $('.name').innerHTML = marked(t, overall(s)); };
  title(p.title);

  function draw() {
    const v = overall(s), gone = (performance.now() - t0) / 1000;
    const left = v - v0 > 0.04 && !paused ? gone / (v - v0) * (1 - v) : 0;
    $('.hl').style.setProperty('--v', v);
    $('.name').setAttribute('aria-valuenow', Math.round(v * 100));
    $('#pct').textContent = Math.round(v * 100) + ' %';
    $('#what').textContent = queued ? 'Waiting for the lecture before this one' : paused ? 'Paused' : STAGES.find(x => x[0] === s.stage)?.[1] || 'Starting';
    $('#sub').textContent = paused ? 'Nothing is running, the PC is all yours.' : left > 50 ? `About ${left > 5400 ? (left / 3600).toFixed(1) + ' hours' : Math.max(1, Math.round(left / 60)) + ' min'} left. You can do something else meanwhile.` : s.detail || 'You can do something else meanwhile.';
    $('#pause').innerHTML = paused ? icon.play + 'Go on' : icon.pause + 'Pause';
    $('#pause').disabled = queued;
    $('.steps').innerHTML = STAGES.filter(([k]) => k !== 'download' || !p.local).map(([k, t]) => { const ok = s.done.includes(k); return `<li class="${ok ? 'ok' : k === s.stage ? 'on' : ''}"><i>${ok ? icon.check : ''}</i>${t}</li>`; }).join('');
  }
  $('#pause').onclick = () => post(`/api/projects/${p.id}/do/${paused ? 'resume' : 'pause'}`).catch(fail);
  $('#stop').onclick = () => post(`/api/projects/${p.id}/do/cancel`).catch(fail);
  $('#gentle').onchange = e => post(`/api/projects/${p.id}/do/gentle`, { on: e.target.checked }).catch(fail);

  const leaves = $('.pile');
  function ghosts() {  // empty places show where pages will land
    $('#found').textContent = seen.size ? plural(s.count || seen.size, 'page') + ' so far' : 'Pages land here as they are found';
    $$('.ghost', leaves).forEach(g => g.remove());
    leaves.insertAdjacentHTML('beforeend', '<div class="ghost"></div>'.repeat(Math.max(0, 6 - seen.size)));
  }
  function arrive(e, fresh = true) {
    s.count = e.count;
    if (!seen.has(e.page)) {
      seen.add(e.page);
      const html = `<div class="leaf ${fresh ? 'new' : ''}"><img src="/files/${esc(p.id)}/${esc(e.page)}.thumb.jpg" alt=""><span class="tag num">${clock(e.t)}</span>${e.erased ? '<span class="tag era" style="position:absolute;left:7px;top:7px">Erased</span>' : ''}</div>`;
      const g = $('.ghost', leaves);
      if (g) g.outerHTML = html; else leaves.insertAdjacentHTML('beforeend', html);
      if (fresh) $('.table').scrollTo({ top: 1e6, behavior: 'smooth' });
    }
    ghosts();
  }
  draw();
  ghosts();
  s.pages.forEach(e => arrive(e, false));
  return {
    reload: route,
    event(e) {
      if (e.project !== p.id) return;
      if (e.type === 'stage') {
        queued = false;
        if (s.stage && s.stage !== e.stage) s.done.push(s.stage);
        Object.assign(s, { stage: e.stage, value: 0, detail: e.detail || '' });
      } else if (e.type === 'progress') Object.assign(s, { value: e.value, detail: e.detail || '' });
      else if (e.type === 'meta' && e.title) { title(e.title); document.title = e.title + ' – Boardlift'; }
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
  app.innerHTML = `<main class="frame"><div class="top">${LOGO}<span class="name">${esc(p.title)}</span><span class="push"></span>${themeButton()}</div><div class="plain-msg"><div><h1>${p.status === 'failed' ? 'This one didn\'t work' : 'Stopped'}</h1><p class="lead">${esc(p.error || 'The pages weren\'t finished. A downloaded video is kept, so starting again is quicker.')}</p><div class="acts"><button class="btn go" id="again">Try again</button><button class="btn plain" id="del">Delete</button></div></div></div><div></div></main>`;
  $('#again').onclick = () => post(`/api/projects/${p.id}/do/retry`, { options: p.options }).then(route).catch(fail);
  $('#del').onclick = () => remove(p);
  return {};
}

route();
