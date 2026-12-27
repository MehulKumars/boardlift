// Everything Python can't do in a browser: decoding video, running the presenter model on the graphics card, and
// reading text. Works while engine.js sleeps, and answers through shared memory or a message.
import * as M from '../vendor/mediabunny.mjs';

let port, ctl, box, set, file = null, limit = Infinity;
let input, track, about, paused = null, wake = null;
const runs = new Map();
let runId = 0, net = null, words = null;

class Trouble extends Error { constructor(code, detail = '') { super(code); this.code = code; this.detail = detail; } }

// ------------------------------------------------------------------------------------------------ opening a video
const NAMES = { avc: 'H.264', hevc: 'H.265 (HEVC)', vp8: 'VP8', vp9: 'VP9', av1: 'AV1' };

async function openVideo() {
  if (about) return about;
  try { await file.slice(0, 1).arrayBuffer(); } catch (e) { throw new Trouble('file-gone', String(e)); }
  if (!file.size) throw new Trouble('empty-file');
  input = new M.Input({ source: new M.BlobSource(file), formats: M.ALL_FORMATS });
  let ok = false;
  try { ok = await input.canRead(); } catch { /* handled below */ }
  if (!ok) { const x = file.name.split('.').pop().toLowerCase(); throw new Trouble(/^(mp4|m4v|mov|mkv|webm|m?ts)$/.test(x) ? 'not-really' : 'unknown-format', x); }
  try { track = await input.getPrimaryVideoTrack(); } catch (e) { throw new Trouble('damaged', String(e)); }
  if (!track) throw new Trouble('no-video');
  if (!track.codec) throw new Trouble('codec', String(track.internalCodecId || ''));
  if (typeof VideoDecoder === 'undefined') throw new Trouble('old-browser', 'VideoDecoder');
  let can = false;
  try { can = await track.canDecode(); } catch { /* same answer */ }
  if (!can) throw new Trouble('codec', NAMES[track.codec] || track.codec);
  const sink = new M.EncodedPacketSink(track);
  let duration = 0, first = null;
  try { first = await sink.getFirstPacket(); duration = await track.computeDuration(); } catch (e) { throw new Trouble('damaged', String(e)); }
  if (!first || !(duration > 0)) throw new Trouble('damaged', 'no pictures or no length');
  let title = '';
  try { title = (await input.getMetadataTags())?.title || ''; } catch { /* optional */ }
  about = { width: track.displayWidth, height: track.displayHeight, full: duration, codec: NAMES[track.codec] || track.codec, title, size: file.size };
  about.duration = Math.min(duration, limit);
  about.gap = await keyGap(sink);
  return about;
}

/** Median time between key frames, from a stretch in the middle. */
async function keyGap(sink) {
  const t = [];
  let p = await sink.getKeyPacket(about.full * 0.4) || await sink.getFirstPacket();
  while (p && t.length < 24) { t.push(p.timestamp); p = await sink.getNextKeyPacket(p); }
  const d = t.slice(1).map((x, i) => x - t[i]).sort((a, b) => a - b);
  return d.length ? d[d.length >> 1] : 0;
}

// ------------------------------------------------------------------------------------------------ pictures
let cv = null, cx = null;
function canvas(w, h) {
  if (!cv || cv.width !== w || cv.height !== h) {
    cv = new OffscreenCanvas(w, h);
    cx = cv.getContext('2d', { willReadFrequently: true, alpha: false });
    if (!cx) throw new Trouble('memory', 'no canvas');
    cx.imageSmoothingQuality = 'high';
  }
  return cx;
}

/** One frame as the planar picture OpenCV expects, scaled to the working size. */
async function planar(s, a, out, at) {
  const [x, y, pw, ph] = a.part || [0, 0, a.w, a.h];
  const c = a.crop || [0, 0, about.width, about.height];
  // straight from the decoder when nothing has to be scaled or turned
  const same = !s.rotation && c[2] === a.w && c[3] === a.h && s.codedWidth >= c[0] + a.w && s.displayWidth === about.width;
  if (same && (s.format === 'I420' || s.format === 'NV12')) {
    const f = s.toVideoFrame();
    try {
      const r = f.visibleRect || { x: 0, y: 0 };
      const rect = { x: r.x + c[0] + x, y: r.y + c[1] + y, width: pw, height: ph };
      if (rect.x % 2 === 0 && rect.y % 2 === 0) {
        const n = pw * ph, q = n >> 2;
        if (f.format === 'I420') {
          await f.copyTo(out.subarray(at, at + n * 1.5), { rect, layout: [{ offset: 0, stride: pw }, { offset: n, stride: pw / 2 }, { offset: n + q, stride: pw / 2 }] });
        } else {
          const t = new Uint8Array(n * 1.5);
          await f.copyTo(t, { rect, layout: [{ offset: 0, stride: pw }, { offset: n, stride: pw }] });
          out.set(t.subarray(0, n), at);
          for (let i = 0, k = n; i < q; i++, k += 2) { out[at + n + i] = t[k]; out[at + n + q + i] = t[k + 1]; }
        }
        return;
      }
    } catch { /* some decoders only offer the slower way */ } finally { f.close(); }
  }
  const g = canvas(pw, ph), kx = c[2] / a.w, ky = c[3] / a.h;
  s.draw(g, c[0] + x * kx, c[1] + y * ky, pw * kx, ph * ky, 0, 0, pw, ph);
  rgbToPlanar(g.getImageData(0, 0, pw, ph).data, pw, ph, out, at);
}

function rgbToPlanar(d, w, h, out, at) {
  const n = w * h;
  for (let i = 0, k = 0; i < n; i++, k += 4) out[at + i] = (66 * d[k] + 129 * d[k + 1] + 25 * d[k + 2] + 4224) >> 8;
  let u = at + n, v = u + (n >> 2);
  for (let y = 0; y < h; y += 2) for (let x = 0; x < w; x += 2) {
    const p = (y * w + x) * 4, q = p + w * 4;
    const r = d[p] + d[p + 4] + d[q] + d[q + 4], g = d[p + 1] + d[p + 5] + d[q + 1] + d[q + 5], b = d[p + 2] + d[p + 6] + d[q + 2] + d[q + 6];
    out[u++] = (-38 * r - 74 * g + 112 * b + 131584) >> 10;
    out[v++] = (112 * r - 94 * g - 18 * b + 131584) >> 10;
  }
}

/** Key frames only: about 50 times less work than decoding everything. */
async function* keyFrames(step, end) {
  const sink = new M.EncodedPacketSink(track), cfg = await track.getDecoderConfig();
  const ready = [];
  let bad = null, poke = null;
  const dec = new VideoDecoder({ output: (f) => { ready.push(f); poke?.(); }, error: (e) => { bad = e; poke?.(); } });
  const until = (test) => new Promise((ok) => { const t = setInterval(() => poke?.(), 50); poke = () => { if (test()) { clearInterval(t); poke = null; ok(); } }; poke(); });
  try {
    dec.configure({ ...cfg, optimizeForLatency: false });
    let p = await sink.getFirstPacket(), last = -1e9;
    if (p && p.type !== 'key') p = await sink.getNextKeyPacket(p);
    while (p && p.timestamp < end) {
      if (p.timestamp - last >= step * 0.8) {
        last = p.timestamp;
        const full = p.isMetadataOnly ? await sink.getKeyPacket(p.timestamp) : p;
        if (bad) throw bad;
        dec.decode(full.toEncodedVideoChunk());
        await until(() => bad || dec.decodeQueueSize + ready.length < 6 || ready.length);
        if (bad) throw bad;
        while (ready.length) yield new M.VideoSample(ready.shift(), {});
      }
      p = await sink.getNextKeyPacket(p, { metadataOnly: true });
    }
    await dec.flush();
    while (ready.length) yield new M.VideoSample(ready.shift(), {});
  } finally {
    ready.forEach((f) => f.close());
    if (dec.state !== 'closed') dec.close();
  }
}

async function* atTimes(times) {
  const sink = new M.VideoSampleSink(track);
  let last = null;
  for await (const s of sink.samplesAtTimestamps(times)) if (s) { yield s; last = s.timestamp; }
  return last;
}

function* steps(a, b, d) { for (let t = a; t < b; t += d) yield t; }

async function stream(a) {
  await openVideo();
  if (a.kind === 'window') return atTimes(steps(a.start, Math.min(a.end, about.duration), 1 / a.fps));
  const fast = about.gap > 0 && about.gap <= Math.max(7, a.step * 1.6);
  if (!fast) return atTimes(steps(0, about.duration, a.step));
  return (async function* () {
    let seen = 0;
    try { for await (const s of keyFrames(a.step, about.duration)) { seen = s.timestamp + 0.01; yield s; } }
    catch (e) {
      // a few decoders refuse key frames on their own; the ordinary way always works
      console.warn('key frames', e);
      yield* atTimes(steps(seen ? seen + a.step : 0, about.duration, a.step));
    }
  })();
}

async function next(id) {
  const r = runs.get(id), size = r.pw * r.ph * 1.5;
  const many = Math.max(1, Math.min(r.a.kind === 'window' ? 24 : 6, Math.floor((set.room - 4096) / size)));
  const out = new Uint8Array(many * size), times = [];
  let end = false;
  while (times.length < many) {
    let x;
    try { x = await r.it.next(); } catch (e) { throw await reading(e); }
    if (x.done) {
      end = true;
      // the file says it's longer than what could be read: a download that stopped halfway
      if (r.a.kind === 'sample' && about.duration - (r.last || 0) > Math.max(15, 3 * Math.max(r.a.step, about.gap))) postMessage({ type: 'note', what: 'cut-short', at: r.last || 0 });
      break;
    }
    r.last = x.value.timestamp;
    try { await planar(x.value, r.a, out, times.length * size); times.push(x.value.timestamp); } finally { x.value.close(); }
  }
  return [{ times, end }, out.subarray(0, times.length * size)];
}

/** Why did reading stop? A file on a stick that was pulled out looks like a decoder problem at first. */
async function reading(e) {
  if (e instanceof Trouble) return e;
  try { await file.slice(0, 64).arrayBuffer(); await file.slice(-64).arrayBuffer(); } catch { return new Trouble('file-gone', String(e)); }
  return new Trouble('damaged', String(e?.message || e));
}

async function oneAt(t) {
  const sink = new M.VideoSampleSink(track);
  for (const back of [0, 0.5, 2]) {
    const s = await sink.getSample(Math.max(0, t - back)).catch(() => null);
    if (s) return s;
  }
  return null;
}

// ------------------------------------------------------------------------------------------------ the presenter model
async function model() {
  if (net) return net;
  const url = new URL('../vendor/people.onnx', import.meta.url);
  let data;
  try {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    data = await r.arrayBuffer();
  } catch (e) { throw new Trouble('model-download', String(e)); }
  const shape = [1, 3, 320, 320];
  const attempt = async (gpu) => {
    const ort = await import(gpu ? '../vendor/ort/ort.webgpu.min.mjs' : '../vendor/ort/ort.wasm.min.mjs');
    ort.env.wasm.wasmPaths = new URL('../vendor/ort/', import.meta.url).href;
    ort.env.wasm.numThreads = self.crossOriginIsolated ? Math.max(1, Math.min(set.gentle ? 2 : 8, (navigator.hardwareConcurrency || 2) - 1)) : 1;
    ort.env.logLevel = 'error';
    const s = await ort.InferenceSession.create(new Uint8Array(data), { executionProviders: [gpu ? 'webgpu' : 'wasm'], graphOptimizationLevel: 'all', logSeverityLevel: 3 });
    const run = async (x) => {
      const t = new ort.Tensor('float32', x, shape), r = await s.run({ [s.inputNames[0]]: t });
      const o = r[s.outputNames[0]], v = await o.getData();
      const c = new Float32Array(v);
      for (const k in r) r[k].dispose?.();
      t.dispose?.();
      return c;
    };
    const p = await run(new Float32Array(3 * 320 * 320));
    if (!p.every(Number.isFinite)) throw new Error('the graphics card returned nonsense');
    const t0 = performance.now();
    await run(new Float32Array(3 * 320 * 320));
    return { run, gpu, ms: performance.now() - t0 };
  };
  if (set.gpu) {
    try {
      const ad = await navigator.gpu?.requestAdapter({ powerPreference: set.gentle ? 'low-power' : 'high-performance' });
      // some drivers never finish; the processor always does
      if (ad) net = await Promise.race([attempt(true), new Promise((_, no) => setTimeout(() => no(new Error('too slow to start')), set.gpuWait || 45000))]);
    } catch (e) { console.warn('no graphics card', e); }
  }
  net ??= await attempt(false);
  net.again = async () => { net = null; set.gpu = false; return model(); };
  postMessage({ type: 'model', gpu: net.gpu, ms: net.ms });
  return net;
}

// ------------------------------------------------------------------------------------------------ reading text
async function reader() {
  if (words) return words;
  const T = (await import('../vendor/tesseract/tesseract.esm.min.js')).default;
  const at = (n) => new URL('../vendor/tesseract/' + n, import.meta.url).href;
  words = await T.createWorker('eng', 1, { workerPath: at('worker.min.js'), corePath: at('core'), langPath: at('lang'), workerBlobURL: false, gzip: true, cacheMethod: 'none', errorHandler: (e) => console.warn('text', e) });
  return words;
}

// ------------------------------------------------------------------------------------------------ answers
const NONE = new Uint8Array(0);
const ops = {
  async gate() { while (paused) await paused; return [{}, NONE]; },
  async probe() { return [await openVideo(), NONE]; },
  async open(a) {
    const id = ++runId, [, , pw, ph] = a.part || [0, 0, a.w, a.h];
    runs.set(id, { a, pw, ph, it: await stream(a) });
    return [{ id }, NONE];
  },
  next: (a) => next(a.id),
  async close(a) { const r = runs.get(a.id); runs.delete(a.id); await r?.it.return?.(); return [{}, NONE]; },
  async still(a) {
    await openVideo();
    const s = await oneAt(a.t);
    if (!s) return [{ ok: false }, NONE];
    const out = new Uint8Array(a.w * a.h * 1.5);
    try { await planar(s, a, out, 0); } finally { s.close(); }
    return [{ ok: true }, out];
  },
  async greys(a) {
    await openVideo();
    const all = [];
    const g = canvas(a.w, a.h), sink = new M.VideoSampleSink(track), keys = new M.EncodedPacketSink(track);
    for (const t of a.times) {
      // the key frame before each moment is enough to see black bars
      const k = await keys.getKeyPacket(t, { metadataOnly: true }).catch(() => null);
      const s = await sink.getSample(k ? k.timestamp : t).catch(() => null);
      if (!s) continue;
      s.draw(g, 0, 0, a.w, a.h); s.close();
      const d = g.getImageData(0, 0, a.w, a.h).data, o = new Uint8Array(a.w * a.h);
      for (let i = 0, p = 0; i < o.length; i++, p += 4) o[i] = (d[p] * 77 + d[p + 1] * 150 + d[p + 2] * 29) >> 8;
      all.push(o);
    }
    const out = new Uint8Array(all.length * a.w * a.h);
    all.forEach((o, i) => out.set(o, i * a.w * a.h));
    return [{ n: all.length }, out];
  },
  async model() { const n = await model(); return [{ gpu: n.gpu, ms: n.ms }, NONE]; },
  async mask(_a, data) {
    const x = new Float32Array(data.buffer, data.byteOffset, data.byteLength / 4);
    let r;
    try { r = await (await model()).run(x); }
    catch (e) { console.warn('model', e); r = await (await net.again()).run(x); }  // the graphics driver restarted
    return [{}, new Uint8Array(r.buffer, r.byteOffset, r.byteLength)];
  },
  async text(a, data) {
    // reading text only gives pages their names and makes the PDF searchable; never lose the pages over it
    if (set.noText) return [{}, NONE];
    try {
      const w = await reader();
      await w.setParameters({ tessedit_pageseg_mode: String(a.mode) });
      const r = await w.recognize(new Blob([data], { type: 'image/png' }), {}, { text: false, tsv: true });
      const t = r.data.tsv || '';
      const head = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n';
      return [{}, new TextEncoder().encode(t.startsWith('level') ? t : head + t)];
    } catch (e) { console.warn('text', e); set.noText = true; postMessage({ type: 'note', what: 'no-text', detail: String(e) }); return [{}, NONE]; }
  },
};

function pack(head, body) {
  const h = new TextEncoder().encode(JSON.stringify(head));
  const b = new Uint8Array(4 + h.length + body.length);
  new DataView(b.buffer).setUint32(0, h.length, true);
  b.set(h, 4); b.set(body, 4 + h.length);
  return b;
}

async function answer({ data: m }) {
  let r;
  try { r = pack(...await ops[m.op](JSON.parse(m.args || '{}'), m.data)); }
  catch (e) {
    const t = e instanceof Trouble ? e : /memory|allocat/i.test(String(e)) ? new Trouble('memory', String(e)) : new Trouble('crash', `${m.op}: ${e?.stack || e}`);
    r = pack({ error: t.code, detail: t.detail }, NONE);
  }
  if (ctl) {
    if (r.length > box.length) r = pack({ error: 'memory', detail: 'answer too large' }, NONE);
    box.set(r);
    Atomics.store(ctl, 1, r.length);
    Atomics.store(ctl, 0, 1);
    Atomics.notify(ctl, 0);
  } else port.postMessage({ id: m.id, reply: r }, [r.buffer]);
}

/** A small picture of the lecture, from a little way in: many videos begin with black. */
async function glimpse() {
  const s = await oneAt(about.duration * 0.12);
  if (!s) return null;
  const c = new OffscreenCanvas(384, 216), g = c.getContext('2d'), k = Math.max(384 / about.width, 216 / about.height);
  s.draw(g, (384 - about.width * k) / 2, (216 - about.height * k) / 2, about.width * k, about.height * k); s.close();
  return c.convertToBlob({ type: 'image/jpeg', quality: 0.8 });
}

/** Decodes a few pictures to find out how fast this device is. */
async function speed() {
  const t0 = performance.now();
  let n = 0;
  const w = Math.min(960, about.width), a = { w: w & ~1, h: Math.round(w * about.height / about.width) & ~1 }, out = new Uint8Array(a.w * a.h * 1.5);
  for await (const s of await stream({ kind: 'sample', step: Math.max(2, about.duration / 40) })) {
    await planar(s, { ...a, crop: null }, out, 0); s.close();
    if (++n >= 10 || performance.now() - t0 > 2500) break;
  }
  if (!n) throw new Trouble('no-pictures');
  return (performance.now() - t0) / n;
}

onmessage = async ({ data: m }) => {
  if (m.type === 'look') {  // the page wants to know what kind of video this is
    try {
      file = m.file; about = null; limit = Infinity; set = { room: 1e7 };
      const d = await openVideo();
      const ms = await speed().catch(async (e) => { throw await reading(e); });
      postMessage({ type: 'looked', about: { ...d, ms, thumb: await glimpse().catch(() => null) } });
    } catch (e) { postMessage({ type: 'looked', error: e.code || 'crash', detail: e.detail || String(e?.stack || e) }); }
  } else if (m.type === 'start') {
    set = m.set; file = m.file || file; limit = m.set.limit || Infinity; port = m.port; about = null;
    if (m.shared) { ctl = new Int32Array(m.shared, 0, 2); box = new Uint8Array(m.shared, 8); }
    port.onmessage = answer;
  } else if (m.type === 'pause') { paused ??= new Promise((ok) => { wake = ok; }); }
  else if (m.type === 'resume') { paused = null; wake?.(); }
};
postMessage({ type: 'here' });
