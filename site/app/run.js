// Starts the engine's two workers and passes on what they say.
import V from './version.js';

const url = (p) => new URL('../' + p, import.meta.url).href;
// Each worker gets an address of its own. When two copies open at the same moment, Safari shares one download between
// them, the second one then goes around sw.js, and the browser refuses to load its parts.
let count = 0;
const worker = (p) => new Worker(`${url(p)}?${++count}`, { type: 'module' });

export const canShare = () => self.crossOriginIsolated === true && typeof SharedArrayBuffer !== 'undefined';
export const canSwitch = () => typeof WebAssembly === 'object' && 'Suspending' in WebAssembly;

export class Problem extends Error {
  constructor(code, detail = '') { super(code); this.code = code; this.detail = detail; }
}

/** What kind of video is this, and how fast can this device read it? */
export function look(file) {
  return new Promise((ok, no) => {
    const w = worker('engine/helper.js');
    const end = (f) => { clearTimeout(t); w.terminate(); f(); };
    const t = setTimeout(() => end(() => no(new Problem('damaged', 'no answer within 60 s'))), 60000);
    w.onmessage = ({ data: m }) => {
      if (m.type === 'here') w.postMessage({ type: 'look', file });
      else if (m.type === 'looked') end(() => (m.about ? ok(m.about) : no(new Problem(m.error, m.detail))));
    };
    w.onerror = (e) => { e.preventDefault(); end(() => no(new Problem(navigator.onLine === false ? 'offline' : 'load', e.message || 'helper.js'))); };
  });
}

const PY = ['vendor/pyodide/', 'vendor/boardlift.zip', 'vendor/mediabunny.mjs'];
const later = [V.files.pillow, V.files.reportlab, V.files.charset];

/** The big files a job needs, so their download can be shown. */
export function needs({ people, gpu, pdf }) {
  const all = Object.keys(V.size);
  const out = all.filter((k) => PY.some((p) => k.startsWith(p)) && (pdf || !later.some((n) => k.endsWith(n))));
  if (people) out.push('vendor/people.onnx', ...all.filter((k) => k.startsWith('vendor/ort/') && (gpu ? /webgpu|asyncify/ : /ort\.wasm|threaded\.(mjs|wasm)$/).test(k)));
  return out;
}

const cacheName = async () => (await caches.keys()).find((k) => k.startsWith('boardlift-big-'));

export async function missing(list) {
  try {
    const n = await cacheName();
    if (!n) return list;
    const c = await caches.open(n), out = [];
    for (const f of list) if (!await c.match(url(f))) out.push(f);
    return out;
  } catch { return list; }
}

export const sizeOf = (list) => list.reduce((s, f) => s + (V.size[f] || 0), 0);

/** Downloads files ahead of time, a few at once, with progress and a second try. */
export async function prepare(list, on, signal) {
  const todo = await missing(list), total = sizeOf(todo);
  let got = 0;
  if (!todo.length) return;
  const one = async (f) => {
    for (let go = 0; ; go++) {
      let mine = 0;
      try {
        const r = await fetch(url(f), { signal });
        if (!r.ok) throw new Error(`${f}: HTTP ${r.status}`);
        const rd = r.body.getReader();
        for (;;) {
          const { done, value } = await rd.read();
          if (done) break;
          mine += value.length; got += value.length;
          on?.(Math.min(got, total), total);
        }
        return;
      } catch (e) {
        got -= mine;
        if (signal?.aborted) throw e;
        if (go >= 2) throw new Problem(navigator.onLine === false ? 'offline' : 'download', String(e?.message || e));
        await new Promise((r) => setTimeout(r, 1200 * (go + 1)));
      }
    }
  };
  const q = [...todo].sort((a, b) => V.size[b] - V.size[a]);
  await Promise.all([1, 2, 3].map(async () => { while (q.length) await one(q.shift()); }));
}

/** One running engine: a video being worked on, or a PDF being written. */
export class Engine {
  constructor({ file, set, onevent, onnote }) {
    Object.assign(this, { file, set, onevent, onnote });
    this.dead = false;
    this.wait = {};
  }

  async start({ disk, resume }) {
    if (!canShare() && !canSwitch()) throw new Problem('needs-reload');
    this.helper = worker('engine/helper.js');
    this.brain = worker('engine/engine.js');
    await new Promise((ok, no) => {
      this.fail = (p) => { if (this.dead) return; const f = this.wait.no || no; this.stop(); f(p); };
      this.helper.onerror = (e) => { e.preventDefault(); this.fail(new Problem('load', `helper: ${e.message || 'could not start'}`)); };
      this.brain.onerror = (e) => { e.preventDefault(); this.fail(new Problem(/memory/i.test(e.message || '') ? 'memory' : 'load', `engine: ${e.message || 'could not start'}`)); };
      this.helper.onmessage = ({ data: m }) => {
        if (m.type === 'here') {
          const ch = new MessageChannel();
          const room = this.set.light ? 9e6 : 26e6, shared = canShare() ? new SharedArrayBuffer(room + 8) : null;
          this.helper.postMessage({ type: 'start', file: this.file, port: ch.port1, shared, set: { ...this.set, room } }, [ch.port1]);
          this.brain.postMessage({ type: 'start', port: ch.port2, shared, disk, resume, files: V.files }, [ch.port2]);
        } else this.onnote?.(m);
      };
      this.brain.onmessage = ({ data: m }) => {
        if (m.type === 'ready') ok(this.found = m.found);
        else if (m.type === 'event') this.onevent?.(m.e, m.data);
        else if (m.type === 'note') this.onnote?.(m);
        else if (m.type === 'done') this.wait.ok?.(JSON.parse(m.project));
        else if (m.type === 'pdf') this.wait.ok?.(m.data);
        else if (m.type === 'failed') this.fail(new Problem(m.code, m.detail));
      };
    });
    return this.found;
  }

  ask(m, t) { return new Promise((ok, no) => { this.wait = { ok, no }; this.brain.postMessage(m, t || []); }); }
  run(spec) { return this.ask({ type: 'run', spec: JSON.stringify(spec) }); }
  pdf(spec, pictures) { return this.ask({ type: 'pdf', spec: JSON.stringify(spec), pictures, wheels: later }, pictures.map((p) => p[1])); }
  pause(on) { this.helper?.postMessage({ type: on ? 'pause' : 'resume' }); }
  stop() { this.dead = true; this.helper?.terminate(); this.brain?.terminate(); }
}
