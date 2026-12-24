// The Boardlift film. Every frame is a pure function of the time, so it can be drawn in any order and repeated exactly.
// The windows hold the real app; only the events of the progress page are replayed faster than they happened.
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const BEAT = 0.625;
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v)), mix = (a, b, u) => a + (b - a) * u;
const io = u => u < .5 ? 8 * u ** 4 : 1 - (-2 * u + 2) ** 4 / 2, out = u => 1 - (1 - u) ** 4, soft = u => u * u * (3 - 2 * u);
const go = (t, a, b, f = io) => f(clamp((t - a) / (b - a)));
const track = (t, K, f = io) => {  // [[time, value or [values]], ...]; holds between equal keys
  if (t <= K[0][0]) return K[0][1];
  for (let i = 1; i < K.length; i++) if (t <= K[i][0]) { const u = f(clamp((t - K[i - 1][0]) / (K[i][0] - K[i - 1][0]))), a = K[i - 1][1], b = K[i][1]; return Array.isArray(a) ? a.map((x, j) => mix(x, b[j], u)) : mix(a, b, u); }
  return K.at(-1)[1];
};
const show = (e, o) => { e.style.opacity = o; e.style.visibility = o > 0.001 ? '' : 'hidden'; };

// ---------------------------------------------------------------- captions
const CAPS = [
  { t: [.25, 4.75], mark: 'The part you need', bottom: 236 },
  { t: [2.5, 4.75], mark: 'is behind the teacher.', bottom: 96 },
  { t: [10.32, 12.5], text: 'Paste a link' },
  { t: [12.8, 17.3], text: 'It watches the whole lecture for you' },
  { t: [17.6, 19.95], text: 'The teacher goes. The writing stays.' },
  { t: [20.1, 22.4], text: 'Even the notes that got wiped off' },
  { t: [22.6, 24.2], text: 'Then make the PDF' },
  { t: [24.5, 25.85], text: 'Print it, search it, study it' },
];
for (const c of CAPS) {
  c.el = document.createElement('div');
  c.el.className = 'cap' + (c.mark ? ' mark' : '');
  if (c.mark) { c.el.textContent = c.mark; c.el.style.bottom = c.bottom + 'px'; } else c.el.innerHTML = c.text.split(' ').map(w => `<span><i>${w}</i></span>`).join(' ');
  $('#caps').append(c.el);
}
function captions(t) {
  for (const { el, t: [a, b], mark } of CAPS) {
    const on = t >= a - .01 && t <= b + .3;
    el.style.visibility = on ? '' : 'hidden';
    if (!on) continue;
    if (mark) { el.style.setProperty('--m', go(t, a, a + .55) * 100 + '%'); el.style.opacity = 1 - go(t, b - .15, b + .1, soft); continue; }
    el.style.opacity = 1 - go(t, b, b + .22, soft);
    $$('i', el).forEach((w, i) => { w.style.transform = `translateY(${(1 - go(t, a + i * .045, a + i * .045 + .5, out)) * 108}%)`; });
  }
}

// ---------------------------------------------------------------- the lecture, the wipe, the lift
const sprites = [], pen = $('#teacher').getContext('2d');
let MAP = [1, 0, 0];  // scale and offset of the app's page inside the video frame
function lecture(t) {
  const W = $('#world');
  show(W, t < 10.35 ? 1 : 0);
  if (t >= 10.35) return;
  const n = Math.min(sprites.length - 1, Math.floor(t * 30));
  pen.clearRect(0, 0, 1240, 1200);
  pen.drawImage(sprites[n], 0, 0);
  $('.scrub i').style.width = 31 + t * .5 + '%';
  // camera: scale and centre in the picture
  const [z, cx, cy] = track(t, [[0, [1.03, 975, 552]], [2.5, [1.075, 1000, 560]], [3.5, [1.6, 1318, 740]], [5, [1.63, 1318, 744]], [6.35, [1.63, 1318, 744]]], u => u);
  const e = go(t, 2.5, 3.5), z2 = t > 2.5 && t < 3.5 ? mix(1.075, 1.6, e) : z, c2 = t > 2.5 && t < 3.5 ? [mix(1000, 1318, e), mix(560, 740, e)] : [cx, cy];
  const flat = [960 - c2[0] * z2, 540 - c2[1] * z2, z2];
  const u = go(t, 6.3, 7.7), d = clamp((t - 6.3) / 3.7);
  const G = $('#ground');
  // the flat view turns into a view from the side
  const x = mix(flat[0], 1062, u), y = mix(flat[1], 612, u), s = mix(flat[2], .43, u);
  G.style.transform = `translate3d(${x}px,${y}px,0) scale(${s}) rotateX(${u * 50}deg) rotateZ(${u * -30 + d * 3 * u}deg)`;
  const lift = go(t, 6.75, 8.1);
  $('#video').style.boxShadow = u > 0 ? `0 0 0 ${2 * u}px #161b2b22,0 ${60 * u}px ${120 * u}px -20px rgba(22,27,43,${.4 * u})` : '';
  $('#video').style.borderRadius = 14 * u + 'px';
  const C = $('#clean'), w = go(t, 5, 5.8, soft), edge = w * 1960 - 20;
  C.style.visibility = t >= 5 ? '' : 'hidden';
  // the wipe is a line on the screen; cut the page along it
  C.style.clipPath = t < 5.8 ? `inset(0 ${1920 - (edge - flat[0]) / flat[2]}px 0 0)` : 'none';
  C.style.overflow = t < 5.8 ? 'hidden' : 'visible';
  C.style.transform = `translate(${-330 * lift}px,${-250 * lift}px) translateZ(${lift * 300 + Math.sin(t * 1.6) * 7 * lift}px)`;
  const im = $('#clean img');
  im.style.boxShadow = lift ? `0 0 0 2px #161b2b1a,${-60 * lift}px ${80 * lift}px ${110 * lift}px ${-20 * lift}px rgba(22,27,43,${.42 * lift})` : '';
  im.style.borderRadius = 10 * u + 'px';
  const L = $('#wipe');
  L.style.visibility = t >= 5 && t < 5.86 ? '' : 'hidden';
  L.style.transform = `translateX(${edge}px)`;
  W.style.transform = `translateY(${-go(t, 9.85, 10.35, u => u ** 3) * 1150}px)`;
}
function brand(t) {
  const B = $('#brand');
  show(B, t > 7.6 && t < 10.3 ? 1 : 0);
  B.style.transform = `translateY(${-go(t, 9.85, 10.3, u => u ** 3) * 1150}px)`;
  const L = $('#brand .logo');
  L.style.opacity = go(t, 7.65, 8.05, soft);
  L.style.transform = `translateX(${(1 - go(t, 7.6, 8.25, out)) * -46}px)`;
  L.style.setProperty('--m', go(t, 8.2, 8.62) * 100 + '%');
  const p = $('#brand p');
  p.style.opacity = go(t, 8.5, 8.95, soft);
  p.style.transform = `translateY(${(1 - go(t, 8.5, 9.1, out)) * 22}px)`;
}

// ---------------------------------------------------------------- the app
const F = Object.fromEntries(['home', 'work', 'rev'].map(k => [k, $('#' + k)]));
const doc = k => F[k].contentDocument, q = (k, s) => doc(k).querySelector(s);
const clocks = new WeakMap();
function still(k, t) {  // hold all animations of the app on the film's clock
  F[k].contentWindow.__now = k === 'work' ? Math.max(0, t - 12.6) * 1000 : t * 1000;
  for (const a of doc(k).getAnimations()) {
    if (!clocks.has(a)) { a.pause(); clocks.set(a, t); }
    const at = (t - clocks.get(a)) * 1000, end = a.effect.getComputedTiming().endTime;
    if (at >= end) a.finish(); else a.currentTime = Math.max(0, at);
  }
}
const VW = 1240, VH = 775, BASE = 1560 / VW;  // the app's window, and how large it is shown
let lens = [BASE, 0, 0];
function look(k, s, zoom, ax = .5, ay = .5) {  // point the lens at an element of the app
  const r = s ? q(k, s).getBoundingClientRect() : { left: 0, top: 0, width: VW, height: VH }, z = BASE * zoom;
  const x = clamp(780 - (r.left + r.width * ax) * z, 1560 - VW * z, 0), y = clamp(424 - (r.top + r.height * ay) * z, 975 - VH * z, 0);
  return [z, x, y];
}
const place = L => { lens = L; $('.lens').style.transform = `translate(${L[1]}px,${L[2]}px) scale(${L[0]})`; };
const spot = (k, s, ax = .5, ay = .5) => { const r = q(k, s).getBoundingClientRect(); return [180 + lens[1] + (r.left + r.width * ax) * lens[0], 232 + winY + lens[2] + (r.top + r.height * ay) * lens[0]]; };
let winY = 0;
const step = {};  // things that happen once, in order
const once = (name, on, f) => { if (on && !step[name]) { step[name] = 1; f(); } };

const LINK = 'https://youtu.be/plate-tectonics';  // too long for a real video, so it can't point at anyone's
const RUN = [['download', 12.75], ['read', 13.3], ['model', 13.6], ['slides', 13.75], ['clean', 14.2], ['match', 14.9], ['stitch', 15.4], ['recover', 16.0], ['erased', 16.55], ['finish', 17.05], [null, 17.4]];
const LAND = [14.375, 15, 15.625, 16.25, 16.875];
let PAGES = [], STILL = [];
const tell = e => { const w = F.work.contentWindow; w.__es.onmessage({ data: JSON.stringify({ project: 'film', ...e }) }); };

function app(t) {
  const W = $('#win'), on = t >= 9.95 && t < 24.6;
  W.style.visibility = on ? '' : 'hidden';
  if (!on) { $('#cursor').style.visibility = 'hidden'; return; }
  winY = (1 - go(t, 9.95, 10.65, out)) * 900 + go(t, 24.02, 24.55, u => u ** 3) * 950;
  W.style.transform = `translateY(${winY}px)`;
  // one view leaves before the next one comes, so two texts never lie on top of each other
  const o = { home: t < 13 ? 1 - go(t, 12.62, 12.76, soft) : 0, work: t >= 12.74 && t < 17.6 ? go(t, 12.74, 12.98, soft) * (1 - go(t, 17.38, 17.5, soft)) : 0, rev: go(t, 17.48, 17.7, soft) };
  for (const k in F) { show(F[k], o[k]); }
  let cur = null, press = 0;

  if (t < 13) {
    const box = q('home', '.demo-sheet'), src = q('home', '[name=src]'), btn = q('home', '.ask .btn');
    box.classList.add('live');
    box.style.setProperty('--cut', '70%');
    if (t < 11.05) { if (doc('home').activeElement === src) src.blur(); } else src.focus();
    src.value = t >= 11.35 ? LINK : '';
    still('home', t);
    const a = look('home', '.box', 1), b = look('home', '.box', 1.62), u = go(t, 10.45, 11.35);
    b[2] = -(q('home', '.lead').getBoundingClientRect().top - 12) * b[0];  // start below the headline, so no line of it is cut
    const L = a.map((v, i) => mix(v, b[i], u)), full = look('home', null, 1), v = go(t, 12.55, 13.1);
    if (t < 12.75) place(L.map((x, i) => mix(x, full[i], v)));
    press = Math.max(0, 1 - Math.abs(t - 12.53) / .11);
    btn.style.transform = `scale(${1 - press * .05})`;
    btn.style.background = t > 12.15 ? '#ffcc1f' : '';
    const p0 = [1500, 1130], p1 = spot('home', '[name=src]', .62, .7), p2 = spot('home', '.ask .btn', .56, .62);
    const m1 = go(t, 10.35, 11), m2 = go(t, 11.6, 12.25);
    cur = [mix(mix(p0[0], p1[0], m1), p2[0], m2), mix(mix(p0[1], p1[1], m1), p2[1], m2) - Math.sin(Math.PI * m2) * 26];
    press = Math.max(press, 1 - Math.abs(t - 11.05) / .1);
  }
  if (t >= 12.6 && t < 17.85) {
    RUN.forEach(([s, a], i) => { if (s) once('s' + i, t >= a, () => tell({ type: 'stage', stage: s })); });
    const i = RUN.findLastIndex(r => t >= r[1]);
    if (i >= 0 && RUN[i][0]) tell({ type: 'progress', value: clamp((t - RUN[i][1]) / (RUN[i + 1][1] - RUN[i][1])), detail: '' });
    LAND.forEach((a, j) => once('p' + j, t >= a - .12, () => tell({ type: 'page', page: PAGES[j].id, t: PAGES[j].t, erased: PAGES[j].kind === 'erased', count: j + 1 })));
    $$('.hl', doc('work')).forEach(h => { h.style.transition = 'none'; });
    if (t >= RUN.at(-1)[1]) tell({ type: 'progress', value: 1, detail: '' });
    still('work', t);
    if (t >= 12.75) place(look('work', null, mix(1, 1.045, go(t, 13, 17.6, soft)), .5, .42));
    if (t < 13) cur = [mix(cur[0], cur[0] + 40, go(t, 12.7, 13)), cur[1] + go(t, 12.7, 13) * 60];
  }
  if (t >= 17.4) {
    const ex = 22.8125, mk = 23.75;
    once('split', true, () => { q('rev', `.cell:nth-child(${STILL[0]})`).click(); q('rev', '[data-mode=split]').click(); });
    once('era', t >= 20, () => { q('rev', '[data-mode=page]').click(); q('rev', '.cell:has(.era)').click(); });
    once('exp', t >= ex + .04, () => q('rev', '#export').click());
    const sh = q('rev', '.sheet');
    if (t < 20) {
      sh.classList.add('live');
      const c = track(t, [[17.4, 30], [18.15, 30], [18.95, 93], [19.35, 93], [20, 90]]);
      sh.style.setProperty('--cut', c + '%');
    }
    if (doc('rev').activeElement?.closest('dialog')) doc('rev').activeElement.blur();
    still('rev', t);
    const full = look('rev', null, 1), near = look('rev', '.sheet', 1.2, .55, .46), nearE = look('rev', '.sheet', 1.3, .5, .5);
    const lp = (a, b, u) => a.map((v, i) => mix(v, b[i], u));
    let L = lp(full, near, go(t, 17.5, 19, soft));
    if (t >= 20) L = lp(lp(near, nearE, go(t, 20, 21.4)), full, go(t, 22, 22.75));
    place(L);
    if (t < 20) {
      const k = spot('rev', '.knob', .5, .5), u = go(t, 17.55, 18.1);
      cur = [mix(1500, k[0], u) + 4, mix(1120, k[1], u) + 6];
      if (t > 19.1) { const v = go(t, 19.15, 20); cur = [cur[0] + v * 60, cur[1] + v * 460]; }
      press = t > 18.12 && t < 19 ? 1 : 0;
    } else if (t > 22.2) {
      const a = spot('rev', '#export', .55, .6), b = q('rev', '#make') ? spot('rev', '#make', .55, .6) : a;
      const u = go(t, 22.2, 22.75), v = go(t, 23.05, 23.6);
      cur = [mix(mix(1300, a[0], u), b[0], v), mix(mix(1120, a[1], u), b[1], v)];
      press = Math.max(0, 1 - Math.abs(t - ex) / .1, 1 - Math.abs(t - mk) / .1);
      if (q('rev', '#make')) { const n = q('rev', '#make'); n.style.transform = `scale(${1 - .05 * Math.max(0, 1 - Math.abs(t - mk) / .1)})`; n.style.background = t > 23.55 ? '#ffcc1f' : ''; }
    }
  }
  const c = $('#cursor');
  c.style.visibility = cur ? '' : 'hidden';
  if (cur) c.style.transform = `translate(${cur[0] - 6}px,${cur[1] - 5}px) scale(${1 - clamp(press) * .14})`;
}

// ---------------------------------------------------------------- the finished PDF, and the end
const SEAT = [[-640, 96, -8, 0], [-335, 40, -4, 1], [335, 40, 4, 1], [640, 96, 8, 0], [0, 10, 0, 2]];
function fan(t) {
  $('#fan').style.visibility = t > 24.2 && t < 27.2 ? '' : 'hidden';
  $$('#fan img').forEach((im, i) => {
    const [x, y, r, z] = SEAT[i], a = 24.32 + [.16, .08, .08, .16, 0][i], u = go(t, a, a + .85, out), g = go(t, 25.82, 26.32, u => u ** 3);
    im.style.zIndex = z;
    im.style.opacity = go(t, a, a + .16, soft);
    im.style.transform = `translate(${x * u}px,${mix(620, y + 90, u) + g * 980}px) rotateX(${(1 - u) * 34}deg) rotate(${r * u}deg) scale(${mix(.7, 1.06, u) + clamp((t - 24.3) / 2) * .02})`;
  });
}
function end(t) {
  const E = $('#end');
  show(E, t > 26.25 ? 1 : 0);
  const L = $('#end .logo'), P = $$('#end p');
  L.style.opacity = go(t, 26.3, 26.6, soft);
  L.style.transform = `translateY(${(1 - go(t, 26.28, 27, out)) * 60}px)`;
  L.style.setProperty('--m', go(t, 26.7, 27.1) * 100 + '%');
  P.forEach((p, i) => { p.style.opacity = go(t, 27 + i * .2, 27.4 + i * .2, soft); p.style.transform = `translateY(${(1 - go(t, 27 + i * .2, 27.6 + i * .2, out)) * 22}px)`; });
}

window.seek = t => { lecture(t); brand(t); app(t); fan(t); end(t); captions(t); };
window.ready = async d => {
  PAGES = d.pages; STILL = d.cells;
  const load = s => new Promise((ok, no) => { const i = new Image(); i.onload = () => i.decode().then(() => ok(i), no); i.onerror = no; i.src = s; });
  for (let i = 0; i < d.sprites; i++) sprites.push(load(`assets/teacher/${String(i).padStart(3, '0')}.webp`));
  (await Promise.all(sprites.splice(0))).forEach(i => sprites.push(i));
  $('#fan').innerHTML = d.fan.map(f => `<img src="assets/${f}">`).join('');
  await Promise.all($$('img').map(i => i.decode()));
  const open = (k, u) => new Promise(ok => { F[k].onload = ok; F[k].src = u; });
  await open('home', '/'); await open('work', '/#/film'); await open('rev', '/#/' + d.project);
  await document.fonts.ready;
};
