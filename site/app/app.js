// Start page, "before you start", working, and everything that can go wrong on the way.
import V from './version.js';
import { $, h, ask, announce, toast, clock, plural, size, about, long, cap, read, write } from './ui.js';
import { describe, BUTTONS, stageName, PROBLEMS } from './words.js';
import { Engine, Problem, look, needs, missing, sizeOf, prepare, canShare, canSwitch } from './run.js';
import * as store from './store.js';
import * as dev from './device.js';

export const screen = $('#screen'), home = $('#home');
const APP = 'https://github.com/MehulKumars/boardlift/releases/latest', LOCAL = 'http://127.0.0.1:47123';
export const S = { file: null, about: null, thumb: '', job: null, opts: { people: !dev.phone, erased: true, gentle: false, ...read('options', {}) } };
let leave = null, touched = false;

// ================================================================ getting from screen to screen
export const go = (to) => { if (location.hash === to) route(); else location.hash = to; };

/** Shows a screen and puts the reading position on its heading, so screen readers start there. */
export function show(el, title) {
  home.hidden = true;
  screen.replaceChildren(el);
  document.title = `${title} | Boardlift`;
  scrollTo(0, 0);
  const t = $('h1', el);
  if (t) { t.tabIndex = -1; t.focus({ preventScroll: true }); }
}

async function route() {
  const at = location.hash;
  if (at && !at.startsWith('#/')) { if (home.hidden) { leave?.(); leave = null; screen.replaceChildren(); home.hidden = false; document.getElementById(at.slice(1))?.scrollIntoView(); } return; }
  const next = await leave?.(at);
  if (next === false) return;
  leave = null;
  const [, what, id, more] = at.split('/');
  if (what === 'ready' && S.file) leave = ready();
  else if (what === 'working' && S.job) leave = working();
  else if (what === 'lecture' && id) leave = await lecture(id, more);
  else if (what) { history.replaceState(null, '', '#/'); start(); }
  else start();
}
addEventListener('hashchange', route);

async function lecture(id, more) {
  const l = await store.load(id);
  if (!l) { trouble(new Problem('gone')); return null; }
  const m = await import(more === 'save' ? './save.js' : './review.js');
  return m.open(l);
}

// ================================================================ home
async function start() {
  screen.replaceChildren();
  home.hidden = false;
  document.title = 'Boardlift: turn a lecture video into a PDF of the board';
  $('#file-wrong').hidden = true;
  if (dev.small) {
    $('#stays').textContent = `It stays on your ${dev.word}. Nothing is uploaded.${dev.phone ? ' Videos under 20 minutes work best.' : ''}`;
    $('.drop h2').textContent = 'Add your video';
  }
  carryOn();
  const all = await store.all();
  $('#mine').hidden = !all.length;
  $('#shelf').replaceChildren(...await Promise.all(all.map(card)));
}

async function card(l) {
  const inn = l.pages.filter((p) => p.include), first = inn[0] || l.pages[0];
  const b = first && await store.picture(l.id, first.file.replace('.jpg', '.thumb.jpg'));
  const li = h('li', h('a', { href: `#/lecture/${l.id}` }, h('img.shot', { alt: '', src: b ? URL.createObjectURL(b) : 'art/page-why.webp', onload: (e) => URL.revokeObjectURL(e.target.src) }), h('b', l.title)),
    h('div.row', { style: 'justify-content:space-between;gap:4px 12px' }, h('span.soft.small', `${plural(inn.length, 'page')}, ${new Date(l.created * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'long' })}`),
      h('button.lnk.small', { type: 'button', 'aria-label': `Delete ${l.title}`, onclick: async () => {
        const yes = await ask({ title: 'Delete these pages?', body: h('p', `"${l.title}" will be removed from this ${dev.word}. Your video and any PDF you saved stay where they are.`), buttons: [{ text: 'Keep them', value: '' }, { text: 'Delete', value: 'yes', danger: true }] });
        if (yes) { await store.remove(l.id); toast('Deleted'); start(); }
      } }, 'Delete')));
  return li;
}

/** Work that was interrupted: the tab was closed, the phone was locked, the browser crashed. */
function carryOn() {
  const j = read('job', null), box = $('#again');
  box.replaceChildren();
  if (!j || S.job) return;
  box.append(h('div.note', h('b', 'Welcome back'), h('p.small', `"${j.title}" stopped at ${j.percent || 0}%. Choose the same video again, ${j.name}, and Boardlift carries on from there.`),
    h('div.row', h('button.btn', { type: 'button', onclick: () => $('#file').click() }, 'Carry on'), h('button.lnk.small', { type: 'button', onclick: () => { write('job', null); store.clearWork(); box.replaceChildren(); $('#choose').focus(); } }, 'Forget it'))));
}

function wrongFile(code, x) {
  const p = describe(code, x), el = $('#file-wrong');
  el.textContent = `${p.title}. ${p.say}`;
  el.hidden = false;
}

const VIDEO = /\.(mp4|m4v|mov|mkv|webm|ts|mts|m2ts|avi|wmv|flv|mpe?g|3gp|ogv)$/i;
export function take(file) {
  touched = true;
  if (!file) return;
  $('#file').value = '';
  if (!file.type.startsWith('video/') && !VIDEO.test(file.name)) { home.hidden = false; return wrongFile('not-video', file.name); }
  if (!file.size) return wrongFile('empty-file');
  if (S.job) { toast('Boardlift is still working on another lecture.'); return go('#/working'); }
  Object.assign(S, { file, about: null, thumb: '', problem: null });
  go('#/ready');
  if (location.hash === '#/ready' && !home.hidden) route();
}
const other = () => { const f = $('#file'); f.onchange = () => take(f.files[0]); f.click(); };

$('#file').onchange = (e) => take(e.target.files[0]);
$('#choose').onclick = other;
let deep = 0;
const hasFile = (e) => [...(e.dataTransfer?.types || [])].includes('Files');
addEventListener('dragenter', (e) => { if (hasFile(e)) { e.preventDefault(); deep++; document.body.classList.add('over'); } });
addEventListener('dragover', (e) => { if (hasFile(e)) e.preventDefault(); });
addEventListener('dragleave', () => { if (--deep <= 0) { deep = 0; document.body.classList.remove('over'); } });
addEventListener('drop', (e) => {
  deep = 0; document.body.classList.remove('over');
  if (!hasFile(e)) return;
  e.preventDefault();
  if (e.dataTransfer.files.length > 1) toast('One lecture at a time: Boardlift took the first video.');
  take(e.dataTransfer.files[0]);
});

// ================================================================ YouTube links
$('#link').onsubmit = async (e) => {
  e.preventDefault();
  touched = true;
  const box = $('#yt'), bad = $('#yt-wrong');
  let u = null;
  try { u = new URL(box.value.trim().replace(/^(?!https?:)/i, 'https://')); } catch { /* said below */ }
  const ok = u && u.hostname.includes('.');
  bad.hidden = ok;
  box.setAttribute('aria-invalid', String(!ok));
  if (!ok) { bad.textContent = box.value.trim() ? 'That doesn\'t look like a link. Copy it from the address bar of the video\'s page.' : 'Paste the link of a lecture first.'; box.focus(); return; }
  await openLink(u.href);
};

/** Is the Windows app open on this computer? It answers this one question and nothing else to websites. */
async function appThere() {
  if (dev.small) return false;
  try {
    const r = await fetch(LOCAL + '/api/hello', { signal: AbortSignal.timeout(20000), targetAddressSpace: 'loopback', cache: 'no-store' });
    return (await r.json()).app === 'boardlift';
  } catch { return false; }
}

async function openLink(url) {
  const btn = $('#link button');
  btn.disabled = true; btn.textContent = 'Looking…';
  announce('Looking for the Boardlift app on this computer');
  const there = await appThere();
  btn.disabled = false; btn.textContent = 'Open link';
  btn.focus();
  const hand = () => window.open(`${LOCAL}/?link=${encodeURIComponent(url)}`, '_blank', 'noopener');
  if (there) {
    const a = await ask({ title: 'Boardlift is running on this computer', body: h('p', 'It opens in a new tab with your link filled in. Start it there, and it downloads the lecture and makes the pages.'), buttons: [{ text: 'Send it to the app', value: 'go', main: true }, { text: 'Not now', value: '' }] });
    if (a) hand();
    return;
  }
  const why = h('p', 'YouTube doesn\'t let websites open its videos, so a website can\'t do this by itself.');
  const a = await ask(dev.small || !dev.windows
    ? { title: dev.small ? 'Links don\'t work on a ' + dev.word : 'Links need the app', body: [why, h('p', dev.small ? 'If you have the video as a file, add it here. Or open the link on a Windows computer with the free app.' : 'The free app opens links on Windows. On a Mac or Linux it can be installed with Python. Or choose the video here if you have it as a file.')], buttons: [{ text: 'Choose a video file', value: 'file', main: true }, ...(dev.small ? [] : [{ text: 'How to install it', value: 'app' }, { text: 'It\'s open, try it', value: 'go' }]), { text: 'Close', value: '' }] }
    : { title: 'Links need the Windows app', body: [why, h('p', 'Get the free app, open it, and press "Open link" again. Or choose the video here if you have it as a file.')], buttons: [{ text: 'Get the app', value: 'app', main: true }, { text: 'Choose a video file', value: 'file' }, { text: 'It\'s open, try it', value: 'go' }, { text: 'Close', value: '' }] });
  if (a === 'app') window.open(dev.windows ? APP : 'https://github.com/MehulKumars/boardlift#get-it', '_blank', 'noopener');
  else if (a === 'file') other();
  else if (a === 'go') hand();
}

// ================================================================ before you start
const pretty = (n) => { const s = n.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ').replace(/\s+/g, ' ').trim(); return s ? cap(s) : 'Lecture'; };

function ready() {
  let on = true, plan = null;
  const o = S.opts, f = S.file, back = read('job', null), same = back && back.name === f.name && back.size === f.size;
  if (same) Object.assign(o, back.opts);
  const pic = h('div.ph'), facts = h('p.soft', size(f.size)), time = h('b', 'Looking at your video…'), hint = h('p.soft.small', 'This takes a few seconds.'), start_ = h('button.go', { type: 'button', disabled: true }, same ? 'Carry on' : 'Make the pages'), first = h('p.soft.small');
  const sw = (key, t, s) => h('label.sw', h('span', h('b', t), h('br'), h('span.soft.small', s)), h('input', { type: 'checkbox', role: 'switch', checked: o[key], disabled: same && key !== 'gentle', onchange: (e) => { o[key] = e.target.checked; write('options', { people: o.people, erased: o.erased, gentle: o.gentle }); tell(); } }));
  const el = h('div.screen.damask.ready', h('div.hill.yellow'),
    h('header.top', h('a.logo', { href: '#/' }, 'Boardlift'), h('button.btn', { type: 'button', onclick: other }, 'Choose another video')),
    h('main.cols#main', h('div.sheet', h('div.stack',
      h('div.file', pic, h('div', { style: 'min-width:0' }, h('h1', { style: 'font-size:clamp(1.8rem,3.4vw,2.5rem)' }, same ? back.title : pretty(f.name)), facts)),
      h('div.time', { role: 'status' }, time, hint),
      h('div.sws', sw('people', 'Take the teacher out', dev.phone ? 'Slow on a phone. Better on a computer.' : 'Fills in the board behind them. Turn it off if nobody is in the picture: it\'s much faster.'),
        sw('erased', 'Keep erased notes', 'Work that was wiped off gets its own page.'), dev.small ? null : sw('gentle', 'Go easy on this computer', 'Slower, but a video call stays smooth.')),
      h('div.row', start_, first))), h('img.side.hide-s', { src: 'art/projector.webp', width: 760, height: 912, alt: '' })));
  show(el, 'Before you start');

  async function tell() {
    if (!S.about) return;
    const v = { ...S.about }, tooLong = dev.small && v.duration > dev.LIMIT * 1.25;
    if (S.part) v.duration = Math.min(v.duration, S.part);
    plan = await dev.plan(v, { people: o.people, erased: o.erased });
    if (!on) return;
    S.plan = plan;
    time.textContent = same ? `${back.percent || 0}% is already done` : `${cap(about(plan.total * (o.gentle ? 1.4 : 1)))} on this ${dev.word}`;
    const slow = o.people && !await dev.hasGpu();
    hint.textContent = tooLong && !S.part ? '' : dev.small ? 'A guess. Keep the screen on and Boardlift open.' : slow && plan.total > 600 ? 'A guess. This browser can\'t use a graphics card, so taking the teacher out is slow. You can use other tabs meanwhile.' : 'A guess, it depends on the lecture. You can use other tabs while it works.';
    if (tooLong && !S.part && !same) hint.append(h('span', `This lecture is ${long(v.duration)} long, which is a lot for a ${dev.word}. `), h('button.lnk', { type: 'button', onclick: () => { S.part = dev.LIMIT; tell(); } }, 'Do the first 20 minutes'), ' or open Boardlift on a computer.');
    else if (S.part) hint.append(' Only the first ', long(v.duration), '. ', h('button.lnk', { type: 'button', onclick: () => { S.part = 0; tell(); } }, 'Do all of it'));
    const free = await store.room(), want = 5e7 + v.duration / 4 * 2.6e5 * Math.min(1, v.width * v.height / 2073600) * (dev.light() ? 0.4 : 1);
    if (free < want) hint.append(h('span.wrong', ` There may not be enough free space: about ${size(want)} is needed while it works, and this browser can use ${size(free)}.`));
    const list = await missing(needs({ people: o.people, gpu: await dev.hasGpu() })), mb = sizeOf(list);
    first.textContent = mb > 1e6 ? `The first time, Boardlift downloads its parts: about ${Math.round(mb * 0.62 / 1e6)} MB.` : '';
    start_.disabled = false;
  }
  S.part = same ? back.limit || 0 : 0;
  (async () => {
    try {
      S.about ??= await look(f);
      if (!on) return;
      const v = S.about;
      facts.textContent = `${long(v.duration)}, ${v.height >= 2000 ? '4K' : `${Math.min(v.width, v.height)}p`}, ${size(f.size)}`;
      if (v.duration < 2) throw new Problem('too-short');
      if (v.thumb) { S.thumb = URL.createObjectURL(v.thumb); pic.replaceWith(h('img.shot', { src: S.thumb, alt: 'A picture from the video' })); }
      if (Math.min(v.width, v.height) < 340) toast('This video is very small. Small text may stay blurred, as it is in the video.');
      await tell();
      announce(`${time.textContent}. Ready to start.`);
    } catch (e) { if (on) trouble(e); }
  })();
  start_.onclick = () => begin({ resume: same });
  return () => { on = false; };
}

// ================================================================ working
const uid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 6);

export async function begin({ resume = false, light = null, people = null } = {}) {
  if (!canShare() && !canSwitch()) return trouble(new Problem(await settled() ? 'needs-reload' : 'private'));
  if (S.job) return go('#/working');
  if (people !== null) S.opts.people = people;
  const old = resume ? read('job', null) : null, o = S.opts;
  const j = S.job = {
    id: old?.id || uid(), title: old?.title || S.about?.title || pretty(S.file.name), opts: { people: o.people, erased: o.erased, gentle: o.gentle }, light: light ?? old?.light ?? dev.light(), limit: S.part || old?.limit || 0,
    created: old?.created || Date.now() / 1000, tries: (old?.tries || 0) + 1, percent: old?.percent || 0, resume, name: S.file.name, size: S.file.size, stage: 'start', part: 0, found: [], since: performance.now(), heard: performance.now(), paused: false,
  };
  // a page that crashed the browser twice needs an easier way, not a third try
  if (resume && j.tries > 2 && !j.light) { j.light = true; j.resume = false; }
  remember(j);
  S.plan = await dev.plan({ ...S.about, duration: Math.min(S.about.duration, j.limit || Infinity) }, { people: o.people, erased: o.erased, light: j.light });
  go('#/working');
  work(j);
}

const remember = (j) => write('job', { id: j.id, title: j.title, opts: j.opts, light: j.light, limit: j.limit, created: j.created, tries: j.tries, percent: Math.floor(j.percent), name: j.name, size: j.size });

/** One lecture at a time, across all tabs. */
function alone(run) {
  if (!navigator.locks) return run();
  return navigator.locks.request('boardlift-work', { ifAvailable: true }, (l) => { if (!l) throw new Problem('busy'); return run(); });
}

async function work(j) {
  let screenLock = null;
  const stayOn = async () => { try { if (document.visibilityState === 'visible') screenLock = await navigator.wakeLock?.request('screen'); } catch { /* battery saver */ } };
  const back = () => { if (document.visibilityState === 'visible') stayOn(); };
  document.addEventListener('visibilitychange', back);
  addEventListener('beforeunload', warn);
  stayOn();
  const files = new Map();
  try {
    await alone(async () => {
      const gpu = await dev.hasGpu();
      j.stop = new AbortController();
      const free = await store.room();
      if (free < 60e6) throw new Problem('disk-full', `${size(Math.max(0, free))} free`);
      j.stage = 'get';
      await prepare(needs({ people: j.opts.people, gpu }), (a, b) => { j.part = a / b; j.bytes = [a, b]; j.heard = performance.now(); draw(j); }, j.stop.signal);
      if (j.gone) return;
      j.stage = 'start'; j.part = 0; j.bytes = null; j.since = performance.now(); draw(j);
      const en = j.engine = new Engine({
        file: S.file, set: { gpu, light: j.light, gentle: j.opts.gentle, limit: j.limit || 0 },
        onnote: (m) => { j.heard = performance.now(); if (m.type === 'model') j.ms = m.ms; if (m.what === 'cut-short') j.cut = m.at; },
        onevent: (e, data) => {
          j.heard = performance.now();
          if (e.type === 'file') files.set(e.name, new Blob([data], { type: 'image/jpeg' }));
          else if (e.type === 'stage') { j.stage = e.stage; j.part = 0; announce(stageName(e.stage, j.opts.people)); }
          else if (e.type === 'progress') j.part = e.value;
          else if (e.type === 'page') { j.found.push({ url: URL.createObjectURL(new Blob([data], { type: 'image/jpeg' })), t: e.t, erased: e.erased }); found(j); }
          else if (e.type === 'warn') toast(e.text);
          draw(j);
        },
      });
      j.watch = setInterval(() => { if (!j.paused && performance.now() - j.heard > 240000) { clearInterval(j.watch); en.fail(new Problem('stuck', `${j.stage} ${j.part}`)); } else draw(j); }, 1000);
      await en.start({ disk: true, resume: j.resume });
      if (j.gone) return;
      const p = await en.run({ title: j.title, created: j.created, light: j.light, width: dev.phone ? 960 : 1280, options: { presenter: j.opts.people, erased: j.opts.erased, recover: !j.light, detail: 'balanced' } });
      en.stop();
      await finish(j, p, files);
    });
  } catch (e) {
    j.engine?.stop();
    if (j.gone) return;
    done(j);
    const code = e.code || 'crash';
    if (code === 'memory' && !j.light) {  // try again with smaller pictures before bothering anyone
      toast('This lecture needs a lot of memory. Boardlift is starting again with smaller pictures.');
      return begin({ light: true });
    }
    if (code === 'crash' && j.tries < 2) { console.error(e.detail || e); toast('Something went wrong, so Boardlift is carrying on from the last finished part.'); return begin({ resume: true }); }
    if (!['busy', 'file-gone', 'offline', 'download', 'model-download', 'stuck', 'crash', 'memory', 'disk-full'].includes(code)) { write('job', null); store.clearWork(); }
    trouble(e, j);
  } finally {
    clearInterval(j.watch);
    document.removeEventListener('visibilitychange', back);
    removeEventListener('beforeunload', warn);
    screenLock?.release().catch(() => {});
  }
}
const warn = (e) => { e.preventDefault(); e.returnValue = ''; };

function done(j) { if (S.job === j) S.job = null; }

async function finish(j, p, files) {
  if (!j.resume) dev.learn(S.plan.total - S.plan.start, p.stats.seconds - (j.idle || 0) / 1000);
  const l = { id: j.id, title: p.title || j.title, created: j.created, name: j.name, size: j.size, duration: Math.min(S.about.duration, j.limit || Infinity), pages: p.pages, notes: [j.cut !== undefined ? `The video file stops at ${clock(j.cut)}, although the lecture should go on until ${clock(S.about.duration)}. It's probably an unfinished download. These are the pages up to there.` : '', j.limit && S.about.duration > j.limit + 5 ? `These are the pages of the first ${long(j.limit)}.` : '', p.stats.warning ? 'People fill a large part of this video. Boardlift works best when slides fill the screen, so look through the pages with care.' : ''].filter(Boolean), app: V.app };
  const kept = await store.save(l, files);
  if (kept) store.protect();
  write('job', null);
  store.clearWork();
  done(j);
  j.found.forEach((x) => URL.revokeObjectURL(x.url));
  const n = l.pages.filter((x) => x.include).length;
  if (document.hidden) document.title = `Ready: ${plural(n, 'page')} | Boardlift`;
  announce(`Finished. ${plural(n, 'page')} ready.`);
  if (!kept) toast('This browser couldn\'t store the pages. Save the PDF before you close this page.');
  go(`#/lecture/${l.id}`);
}

const ORDER = ['read', 'model', 'slides', 'clean', 'match', 'stitch', 'recover', 'erased', 'finish'];
/** How far along, and how long still. Starts from the guess and corrects it with the speed seen so far. */
function measure(j) {
  const p = S.plan, i = ORDER.indexOf(j.stage), t = performance.now() - (j.idle || 0);
  if (i < 0) return { v: j.percent, left: p.total };
  if (j.at !== j.stage) {  // a new part has begun: remember how long the last one really took
    if (j.at) { j.real = (j.real || 0) + (t - j.began) / 1000; j.guess = (j.guess || 0) + p[j.at]; }
    j.at = j.stage; j.began = t; j.first ??= t;
  }
  const pace = j.guess > 5 ? Math.min(4, Math.max(0.3, j.real / j.guess)) : 1, spent = (t - j.began) / 1000;
  const whole = j.part > 0.02 ? Math.max(spent / j.part, spent + 1) : Math.max(p[j.stage] * pace, spent * 1.3);
  const left = whole - spent + ORDER.slice(i + 1).reduce((x, k) => x + p[k] * pace, 0) + 1, gone = (t - j.first) / 1000;
  j.base ??= j.percent;
  j.percent = Math.max(j.percent, Math.min(99, j.base + (100 - j.base) * gone / (gone + left)));
  return { v: j.percent, left };
}

let ui = null;
function draw(j) {
  if (!ui || ui.job !== j) return;
  const { v, left } = measure(j), getting = j.stage === 'get';
  ui.num.textContent = getting ? `${Math.round(j.part * 100)}%` : `${Math.floor(v)}%`;
  ui.now.textContent = j.paused ? 'Paused' : getting ? 'Downloading Boardlift\'s parts' : j.stage === 'start' ? 'Starting' : stageName(j.stage, j.opts.people);
  ui.left.textContent = j.paused ? 'Nothing is lost. Carry on whenever you like.' : getting ? `${size(j.bytes?.[0] || 0)} of ${size(j.bytes?.[1] || 1)}, only this once` : `${cap(about(left))} left`;
  if (performance.now() - j.heard > 60000 && !j.paused) ui.left.textContent = 'This part takes longer. It\'s still working.';
  ui.fly.style.marginTop = `${Math.round(120 - 110 * v / 100)}px`;
  document.title = `${ui.num.textContent} ${j.title} | Boardlift`;
  if (Math.floor(v) >= (ui.said || 0) + 10 && !getting) { ui.said = Math.floor(v / 10) * 10; announce(`${ui.said} percent`); }
  if (Math.floor(v) !== ui.kept) { ui.kept = Math.floor(v); remember(j); }
}
function found(j) {
  if (!ui || ui.job !== j) return;
  ui.count.textContent = j.found.length ? `${plural(j.found.length, 'page')} so far` : 'Pages land here';
  const last = j.found.at(-1);
  if (last) { const blank = ui.list.querySelector('.blank'); if (blank) blank.replaceWith(tile(last)); else ui.list.append(tile(last)); }
}
const tile = (x) => h('li', h('img.shot', { src: x.url, alt: `A page from ${clock(x.t)}`, loading: 'lazy' }), h('span.small.soft', clock(x.t), x.erased ? ', erased note' : ''));

function working() {
  const j = S.job;
  const pause = h('button.btn', { type: 'button', onclick: () => { j.paused = !j.paused; if (j.paused) j.stopped = performance.now(); else j.idle = (j.idle || 0) + performance.now() - j.stopped; j.engine?.pause(j.paused); pause.textContent = j.paused ? 'Carry on' : 'Pause'; j.heard = performance.now(); announce(j.paused ? 'Paused' : 'Carrying on'); draw(j); } }, j.paused ? 'Carry on' : 'Pause');
  ui = { job: j, num: h('h1', '0%'), now: h('p.now'), left: h('p'), count: h('h2', 'Pages land here'), fly: h('img.lift', { src: 'art/balloon.webp', width: 700, height: 1232, alt: '' }), list: h('ul.found', { tabindex: 0, 'aria-label': 'Pages found so far' }, j.found.map(tile), Array.from({ length: Math.max(0, 3 - j.found.length) }, () => h('li.blank', { 'aria-hidden': 'true' }))) };
  show(h('div.screen.sky.work', h('div.hill.green'), h('div.hill.red'),
    h('header.top.on-dark', { style: 'color:#fff' }, h('span.logo', 'Boardlift'), h('span', { style: 'font-weight:600;min-width:0' }, j.title)),
    h('main.cols#main', h('div.much', ui.num, ui.now, ui.left, ui.fly),
      h('div.sheet', h('div.stack', ui.count, ui.list,
        h('div', { style: 'border-top:1.5px solid var(--ink);padding-top:18px' }, h('div.row', pause, h('button.btn', { type: 'button', onclick: stop }, 'Stop'),
          h('span.soft.small', { style: 'flex:1 1 220px' }, dev.small ? 'Keep this page open and the screen on. If it closes, Boardlift carries on from the last finished part.' : 'Keep this tab open. If it closes, Boardlift carries on from the last finished part.'))))))), 'Working');
  if (j.found.length) ui.count.textContent = `${plural(j.found.length, 'page')} so far`;
  draw(j);
  async function stop() {
    const a = await ask({ title: 'Stop making the pages?', body: h('p', 'What has been done so far is thrown away. Your video stays as it is.'), buttons: [{ text: 'Keep going', value: '' }, { text: 'Stop', value: 'yes', danger: true }] });
    if (!a || S.job !== j) return;
    j.gone = true; j.stop?.abort(); j.engine?.stop(); done(j); write('job', null); setTimeout(store.clearWork, 500);
    go('#/ready');
  }
  return (to) => {
    if (S.job === j && !to.startsWith('#/lecture')) { ui = null; toast('Boardlift keeps working.', { text: 'Show it', run: () => go('#/working') }); }
    ui = null;
  };
}

// ================================================================ when something goes wrong
export function trouble(e, j = null) {
  const code = PROBLEMS[e.code] ? e.code : 'crash', p = describe(code, e.detail);
  if (code === 'crash') console.error(e.detail || e);
  const part = dev.LIMIT && S.about && S.about.duration > dev.LIMIT && !(j?.limit);
  const act = {
    another: other, app: () => window.open(APP, '_blank', 'noopener'), reload: () => location.reload(), home: () => go('#/'), back: () => history.back(),
    retry: () => (j || S.about ? begin({ resume: !!read('job', null) && code !== 'memory' }) : S.file ? go('#/ready') : go('#/')),
    part: () => { S.part = dev.LIMIT; begin({ light: true }); }, lighter: () => begin({ light: true }), 'no-people': () => begin({ people: false }),
    'by-hand': async () => { const l = { id: uid(), title: pretty(S.file.name), created: Date.now() / 1000, name: S.file.name, size: S.file.size, duration: S.about?.duration || 0, pages: [], byHand: true, app: V.app }; await store.save(l); go(`#/lecture/${l.id}`); },
    report: () => window.open('https://github.com/MehulKumars/boardlift/issues/new?' + new URLSearchParams({ title: `Website: ${p.title}`, body: facts() }), '_blank', 'noopener'),
  };
  const facts = () => ['What I was doing:\n\n', '---', `Problem: ${e.code || 'crash'}`, `Boardlift website ${V.app} (${V.build})`, `Browser: ${navigator.userAgent}`, `Shared memory: ${canShare()}, cores: ${navigator.hardwareConcurrency || '?'}, memory: ${navigator.deviceMemory || '?'}`, S.about ? `Video: ${S.about.width}x${S.about.height}, ${S.about.codec}, ${clock(S.about.duration)}, ${size(S.about.size)}` : '', String(e.detail || e.message || '').slice(-1500)].join('\n');
  const list = p.do.filter((k) => (k !== 'part' || part) && (k !== 'retry' || S.file || code === 'busy'));
  const el = h('div.screen.damask-g', h('header.top.on-dark', h('a.logo', { href: '#/' }, 'Boardlift')),
    h('main.trouble#main', h('div.sheet-p', h('div.stack', h('h1', p.title), h('p', p.say), p.tip ? h('p', p.tip) : null,
      h('div.row', list.map((k, i) => h(i ? 'button.btn' : 'button.go', { type: 'button', onclick: act[k] }, k === 'app' && !dev.windows ? 'About the app' : BUTTONS[k]))),
      h('details', h('summary', 'Details for someone who can help'), h('pre', { tabindex: 0 }, facts()), h('button.btn', { type: 'button', onclick: async () => { try { await navigator.clipboard.writeText(facts()); toast('Copied'); } catch { toast('Select the text and copy it.'); } } }, 'Copy'))))));
  show(el, p.title);
  announce(p.title);
}
addEventListener('error', (e) => { if (e.error) console.error(e.error); });
addEventListener('unhandledrejection', (e) => { if (e.reason instanceof Problem) { e.preventDefault(); trouble(e.reason); } });

// ================================================================ setting up
/** Has the service worker taken over? It brings shared memory and offline use. */
let settle;
const settled = () => settle;
settle = (async () => {
  if (!('serviceWorker' in navigator) || !isSecureContext) return false;
  try {
    const had = !!navigator.serviceWorker.controller;
    await navigator.serviceWorker.register('sw.js');
    await navigator.serviceWorker.ready;
    if (!navigator.serviceWorker.controller) await Promise.race([new Promise((ok) => navigator.serviceWorker.addEventListener('controllerchange', ok, { once: true })), new Promise((ok) => setTimeout(ok, 3000))]);
    // shared memory is only there after a reload. Do that once, at once, and never when someone has begun
    if (!canShare() && !sessionStorage.getItem('fresh') && !touched && !S.file && document.activeElement !== $('#yt') && (!location.hash || location.hash === '#/')) {
      sessionStorage.setItem('fresh', '1');
      location.reload();
    }
    return had || !!navigator.serviceWorker.controller;
  } catch (e) { console.warn('offline use', e); return false; }
})();
for (const k of ['pointerdown', 'keydown']) addEventListener(k, () => { touched = true; }, { once: true });
route();
