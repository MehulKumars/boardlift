// Runs Boardlift's Python. Python works without pausing, so while it waits for a video frame this whole worker sleeps
// and helper.js does the work. Two ways to do that:
//   shared memory: this worker sleeps on a flag. Works in every browser once the service worker has set the page up.
//   stack switching: the browser itself pauses Python. Chrome and Edge can do that on the very first visit.
import { loadPyodide } from '../vendor/pyodide/pyodide.mjs';
import { Pack, mount } from './pack.js';

const B = '../vendor/pyodide/';
let port, ctl, box, seq = 0, py, disk = null, lastSave = 0;
const open = new Map();
const text = new TextDecoder();

const say = (m, t) => postMessage(m, t || []);

function unpack(b) {
  const n = new DataView(b.buffer, b.byteOffset, 4).getUint32(0, true);
  return [text.decode(b.slice(4, 4 + n)), b.subarray(4 + n)];
}

function askShared(op, args, data) {
  Atomics.store(ctl, 0, 0);
  port.postMessage({ op, args, data }, data ? [data.buffer] : []);
  while (Atomics.load(ctl, 0) === 0) Atomics.wait(ctl, 0, 0);
  return unpack(box.slice(0, Atomics.load(ctl, 1)));
}

function askLater(op, args, data) {
  return new Promise((ok) => {
    open.set(++seq, ok);
    port.postMessage({ id: seq, op, args, data }, data ? [data.buffer] : []);
  });
}

/** Copies a NumPy array out of Python's memory. */
function bytes(x) {
  if (!x) return null;
  const b = x.getBuffer('u8');
  try { return b.data.slice(b.offset, b.offset + b.nbytes); } finally { b.release(); }
}

async function near() {
  const memory = new WebAssembly.Memory({ initial: 32, maximum: 512 });
  const r = await fetch(new URL('near.wasm', import.meta.url));
  const { instance, module } = await WebAssembly.instantiate(await r.arrayBuffer(), { env: { memory, abort() {} } });
  // the index of a long lecture is big, so it gets memory of its own, which is given back afterwards
  const index = (bank, start, least) => {
    const B = bank.getBuffer('i16'), T = start.getBuffer('i32');
    try {
      const n = T.data.length - 1, at = 1024, st = at + B.data.length * 2, res = st + T.data.length * 4, pages = Math.ceil((res + n * 4 + 64) / 65536);
      const own = new WebAssembly.Memory({ initial: pages, maximum: pages });
      new Int16Array(own.buffer, at, B.data.length).set(B.data); new Int32Array(own.buffer, st, n + 1).set(T.data);
      const x = new WebAssembly.Instance(module, { env: { memory: own, abort() {} } });
      return (i, out) => { x.exports.votes(at, st, n, i, least, res); const O = out.getBuffer('i32'); try { O.data.set(new Int32Array(own.buffer, res, n)); } finally { O.release(); } };
    } finally { B.release(); T.release(); }
  };
  const best = (a, b, out) => {
    const A = a.getBuffer('i16'), C = b.getBuffer('i16'), O = out.getBuffer('i32');
    try {
      const n = A.data.length, m = C.data.length, at = 1024, need = at + (n + m) * 2 + O.data.length * 4 + 64;
      if (memory.buffer.byteLength < need) memory.grow(Math.ceil((need - memory.buffer.byteLength) / 65536));
      const I = new Int16Array(memory.buffer);
      I.set(A.data, at / 2); I.set(C.data, at / 2 + n);
      const res = (at + (n + m) * 2 + 15) & ~15;
      instance.exports.near(at, n / 128, at + n * 2, m / 128, res);
      O.data.set(new Int32Array(memory.buffer, res, O.data.length));
    } finally { A.release(); C.release(); O.release(); }
  };
  return { best, index };
}

async function start(m) {
  port = m.port;
  if (m.shared) { ctl = new Int32Array(m.shared, 0, 2); box = new Uint8Array(m.shared, 8); }
  else port.onmessage = (e) => { const f = open.get(e.data.id); open.delete(e.data.id); f(unpack(e.data.reply)); };

  py = await loadPyodide({ indexURL: new URL(B, import.meta.url).href });
  const whl = (n) => new URL(B + n, import.meta.url).href;
  await py.loadPackage([whl(m.files.numpy), whl(m.files.opencv)], { messageCallback() {}, checkIntegrity: false });
  const lib = await (await fetch(new URL('../vendor/boardlift.zip', import.meta.url))).arrayBuffer();
  py.FS.mkdirTree('/lib/boardlift');
  py.unpackArchive(lib, 'zip', { extractDir: '/lib/boardlift' });
  if (m.disk) {
    try {
      const root = await navigator.storage.getDirectory();
      const d = await root.getDirectoryHandle('work', { create: true });
      const f = async (n) => (await d.getFileHandle(n, { create: true })).createSyncAccessHandle();
      const data = await f('data'), list = await f('list');
      if (!m.resume) { list.truncate(0); data.truncate(0); }
      disk = mount(py.FS, new Pack(data, list), '/w');
    } catch (e) { say({ type: 'note', what: 'no-disk', detail: String(e) }); }
  }
  if (!disk) py.FS.mkdirTree('/w');
  await py.runPythonAsync('import sys; sys.path.insert(0, "/lib/boardlift"); import bridge');
  const br = py.pyimport('bridge');
  br.near = await near();
  br.tell = (json, data) => {
    const d = data ? bytes(data) : null;
    say({ type: 'event', e: JSON.parse(json), data: d }, d ? [d.buffer] : []);
    const now = performance.now();
    if (disk && (now - lastSave > 20000 || json.includes('"stage"') && json.includes('"type": "stage"'))) { lastSave = now; disk.save(); }
  };
  if (ctl) br.ask = (op, args, data) => askShared(op, args, bytes(data));
  else {
    br.later = (op, args, data) => askLater(op, args, bytes(data));
    py.runPython('import bridge\nfrom pyodide.ffi import run_sync\nbridge.ask = lambda op, args, data=None: run_sync(bridge.later(op, args, data))');
  }
  // when Python itself breaks, nobody would hear of it otherwise
  const old = py._api.on_fatal;
  py._api.on_fatal = (e) => { fail(e); old?.(e); };
  say({ type: 'ready', found: disk?.found || 0 });
}

async function call(fn, arg) {
  py.globals.set('ARG_', arg);
  return py.runPythonAsync(`import bridge\nbridge.${fn}(ARG_)`);
}

/** Python's errors, sorted into kinds the page can explain. */
function kind(e) {
  const s = `${e?.name || ''} ${e?.message || e}`;
  const t = /Trouble: ([a-z-]+)/.exec(s);
  if (t) return t[1];
  if (/Quota|disk is full|No space available|No space left|Errno 28|OSError: \[Errno 51\]/i.test(s)) return 'disk-full';
  if (/MemoryError|out of memory|Insufficient memory|memory access out of bounds|Array buffer allocation failed|Cannot enlarge memory|bad_alloc|unreachable|table index is out of bounds/i.test(s)) return 'memory';
  if (/too short to have slides/.test(s)) return 'too-short';
  if (/No slides or writing were found/.test(s)) return 'nothing-found';
  if (/UserError: Nothing|no pages|Every page/i.test(s)) return 'no-pages';
  if (/Failed to fetch|NetworkError|Load failed|dynamically imported module/i.test(s)) return 'network';
  return 'crash';
}

let failed = false;
function fail(e) {
  if (failed) return;
  failed = true;
  say({ type: 'failed', code: kind(e), detail: String(e?.stack || e?.message || e).slice(-3000) });
}
addEventListener('unhandledrejection', (e) => fail(e.reason));

onmessage = async ({ data: m }) => {
  try {
    if (m.type === 'start') await start(m);
    else if (m.type === 'run') {
      const r = await call('run', m.spec);
      disk?.save();
      say({ type: 'done', project: r });
    } else if (m.type === 'pdf') {
      const w = (n) => new URL(B + n, import.meta.url).href;
      await py.loadPackage(m.wheels.map(w), { messageCallback() {}, checkIntegrity: false });
      py.FS.mkdirTree('/pdf/pages');
      for (const f of py.FS.readdir('/pdf/pages')) if (f[0] !== '.') py.FS.unlink('/pdf/pages/' + f);
      for (const [n, b] of m.pictures) py.FS.writeFile('/pdf/pages/' + n, new Uint8Array(b));
      const r = await call('save_pdf', m.spec);
      const b = r.toJs(); r.destroy();
      const c = b.slice();
      say({ type: 'pdf', data: c }, [c.buffer]);
    }
  } catch (e) { fail(e); }
};
