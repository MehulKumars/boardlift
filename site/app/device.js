// What this device can do, and how long a lecture will take on it.
import { canShare } from './run.js';
import { read, write } from './ui.js';

const ua = navigator.userAgent;
export const ios = /iPhone|iPad|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
export const phone = navigator.userAgentData?.mobile ?? (/Android.*Mobile|iPhone|iPod/.test(ua));
export const tablet = !phone && (ios || /Android/.test(ua));
export const small = phone || tablet;
export const windows = /Windows/.test(ua);
export const word = phone ? 'phone' : tablet ? 'tablet' : 'computer';
const cores = navigator.hardwareConcurrency || 2, mem = navigator.deviceMemory || (small ? 3 : 8);

let gpu = null;
export function hasGpu() {
  gpu ??= (async () => {
    try { const a = await navigator.gpu?.requestAdapter(); return !!a && !a.info?.isFallbackAdapter && !a.isFallbackAdapter; } catch { return false; }
  })();
  return gpu;
}

/** 1 = the computer the times below were measured on. Bigger is slower. */
let speed = 0;
export function slowness() {
  if (speed) return speed;
  const a = new Float32Array(1 << 16).map((_, i) => i % 97), b = new Float32Array(1 << 16);
  const run = () => { const t = performance.now(); for (let k = 0; k < 40; k++) for (let i = 2; i < a.length - 2; i++) b[i] = (a[i - 2] + a[i - 1] * 2 + a[i] * 3 + a[i + 1] * 2 + a[i + 2]) * 0.11 + b[i] * 0.01; return performance.now() - t; };
  run();
  speed = Math.min(6, Math.max(0.15, Math.min(run(), run(), run()) / 11));
  return speed;
}

export const LIMIT = 20 * 60;  // seconds a phone does well
export const light = () => small || mem <= 4;

/** Seconds per stage. Slides per minute are a guess, so everything here is one too. */
export async function plan(v, o) {
  const s = slowness(), g = await hasGpu(), lite = light() || o.light;
  const size = Math.min(1, (v.width * v.height) / (1920 * 1080)) * (lite ? 0.3 : 1);
  const views = 4 + v.duration / 38, boards = 2 + v.duration / 110, step = Math.max(v.duration < 240 ? 1.5 : 4, v.gap || 4);
  const fast = v.gap > 0 && v.gap <= 7;
  const one = g ? 0.06 : 3.7 * s / Math.min(canShare() ? Math.max(1, cores - 1) : 1, 6);
  const shots = Math.min(10, 1.5 + 40 / step) * (one > 1.2 ? 0.3 : one > 0.25 ? 0.5 : 1);
  const p = {
    start: 4 * s,
    read: (v.duration / step) * ((v.ms * (0.4 + size)) / 1000 + 0.012 * s) + (fast ? 0 : v.duration * 0.02 * s),
    model: o.people ? 2 + one * 2 : 0,
    slides: views * (0.25 + (o.people ? one * 0.3 : 0)) * (0.4 + 0.6 * size) + (o.people ? one * 12 : 0),
    clean: views * (0.32 * s * size + (o.people ? shots * one * 1.8 : 0)),
    match: views * (0.33 + 7 * 0.055) * s,
    stitch: boards * 3.4 * s * size,
    recover: o.people && one < 0.25 ? boards * 0.5 * (60 * 4 * (one + 0.02 * s)) * 0.4 : 0,
    erased: o.erased ? boards * (0.6 * s * size + (o.people ? one * 2 : 0)) + 1 : 0,
    finish: boards * (1.1 + 0.5) * s,
  };
  const known = read('pace', 1);
  for (const k in p) p[k] *= known;
  p.total = Object.values(p).reduce((a, b) => a + b, 0);
  return p;
}

/** Remembers how far off the guess was, so the next one is better. */
export function learn(guess, real) {
  if (guess > 5 && real > 5) write('pace', Math.min(6, Math.max(0.2, read('pace', 1) * (0.4 + 0.6 * real / guess))));
}
