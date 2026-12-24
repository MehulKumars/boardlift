// The picture on the start page: a small lecture whose last line sits behind the teacher. The wipe shows what
// Boardlift does. It plays once, then follows the pointer. Drawn here, so it stays sharp and needs no download.
import { $ } from './kit.js';

const wave = (x, y, a, n, len, amp) => {
  let d = `M0 0`;
  for (let i = 0; i < n; i++) d += ` q${len / 4} ${-amp} ${len / 2} 0 t${len / 2} 0`;
  return `<path d="${d}" transform="translate(${x} ${y}) rotate(${a})"/>`;
};
const BOARD = `<rect width="1600" height="900" fill="#fff"/>
<g font-family="Kalam,cursive" fill="#1c2233">
<text x="90" y="138" font-size="84" font-weight="700">Why is the sky blue?</text>
<path d="M94 170c190-10 420-14 742-4" fill="none" stroke="#1c2233" stroke-width="6" stroke-linecap="round"/>
<g fill="none" stroke-width="7" stroke-linecap="round" stroke-linejoin="round">
<g stroke="#e8a200"><circle cx="196" cy="352" r="62" fill="#ffe27a"/><path d="M196 262v-30M196 442v30M106 352H76M286 352h30M132 288l-21-21M260 288l21-21M132 416l-21 21M260 416l21 21"/></g>
<g stroke="#c4302b">${wave(352, 316, 7, 6, 88, 30)}<path d="m872 360 26 20-32 12"/></g>
<g stroke="#2456d6">${wave(352, 392, 4, 3, 62, 26)}</g>
<g stroke="#1c2233"><circle cx="576" cy="424" r="25" fill="#e6eaf2"/><circle cx="612" cy="446" r="25" fill="#e6eaf2"/></g>
<g stroke="#2456d6">${wave(560, 484, 118, 2, 62, 24)}${wave(606, 492, 78, 2, 62, 24)}${wave(652, 470, 34, 2, 62, 24)}${wave(566, 388, 236, 1, 62, 24)}</g></g>
<text x="160" y="532" font-size="42">sunlight</text><text x="712" y="640" font-size="42" fill="#2456d6">scattered blue</text><text x="694" y="300" font-size="42" fill="#c4302b">red goes straight on</text>
<text x="90" y="742" font-size="46">Air scatters blue about 6 times more than red.</text>
<rect x="1004" y="470" width="476" height="62" rx="7" fill="#ffd84d"/><rect x="1004" y="540" width="392" height="62" rx="7" fill="#ffd84d"/>
<text x="1016" y="518" font-size="52" font-weight="700">So blue reaches you</text><text x="1016" y="588" font-size="52" font-weight="700">from every side.</text>
</g>`;
const TEACHER = `<g>
<rect x="1066" y="470" width="392" height="480" rx="62" fill="#23262f"/>
<path d="M1034 940c4-150 34-232 150-262h156c116 30 146 112 150 262z" fill="#33456b"/>
<path d="M1118 800c-54 26-116 18-152-52" fill="none" stroke="#33456b" stroke-width="86" stroke-linecap="round"/>
<circle cx="956" cy="716" r="45" fill="#c99470"/><g stroke="#c99470" stroke-width="21" stroke-linecap="round"><path d="m930 690-22-50M950 678l-8-58M974 678l10-56M992 696l30-44"/></g>
<path d="M1224 596h76v80c0 28-76 28-76 0z" fill="#b27e5e"/><path d="m1188 676 74 78 74-78-20-16-54 54-54-54z" fill="#28344a"/>
<ellipse cx="1262" cy="478" rx="116" ry="118" fill="#261e1e"/><ellipse cx="1166" cy="520" rx="18" ry="26" fill="#b27e5e"/><ellipse cx="1358" cy="520" rx="18" ry="26" fill="#b27e5e"/>
<ellipse cx="1262" cy="522" rx="94" ry="112" fill="#c99470"/><path d="M1156 502c-4-122 50-146 106-146s110 24 106 146c-24-52-62-70-106-70s-82 18-106 70z" fill="#261e1e"/>
<g class="eyes"><circle cx="1227" cy="520" r="20" fill="#fff"/><circle cx="1297" cy="520" r="20" fill="#fff"/><circle cx="1223" cy="523" r="9" fill="#282222"/><circle cx="1293" cy="523" r="9" fill="#282222"/></g>
<g fill="none" stroke="#22222a" stroke-width="6"><circle cx="1227" cy="522" r="30"/><circle cx="1297" cy="522" r="30"/><path d="M1257 520h10"/></g>
<path d="M1236 584c14 18 38 18 52 0z" fill="#7a3030"/></g>`;
const svg = (inner, extra = '') => `<svg viewBox="0 0 1600 900" aria-hidden="true" ${extra}>${inner}</svg>`;

export const demo = () => `<figure class="demo" role="img" aria-label="A lecture on a whiteboard. On one side of the line the teacher covers the last sentence, on the other side the teacher is gone and the sentence can be read.">
<div class="demo-sheet">${svg(BOARD)}<div class="demo-video">${svg(BOARD + TEACHER)}<span class="demo-bar"><i></i></span></div><span class="knob" aria-hidden="true"></span></div></figure>`;

export function play(root) {
  const box = $('.demo-sheet', root);
  if (!box) return;
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const to = v => box.style.setProperty('--cut', v + '%');
  if (still) to(70);
  else setTimeout(() => { if (box.isConnected && !box.classList.contains('live')) { to(100); setTimeout(() => box.classList.contains('live') || to(70), 3200); } }, 700);
  const move = e => {
    const r = box.getBoundingClientRect();
    box.classList.add('live');  // no easing while the pointer leads
    to(Math.min(100, Math.max(0, (e.clientX - r.left) / r.width * 100)));
  };
  box.onpointermove = move;
  box.onpointerdown = move;
  box.onpointerleave = () => { box.classList.remove('live'); to(70); };
}
