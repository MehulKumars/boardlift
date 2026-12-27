import { webkit } from 'playwright';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { extname } from 'node:path';
const T = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.wasm': 'application/wasm', '.webp': 'image/webp', '.json': 'application/json', '.woff2': 'font/woff2' };
const cases = {
  asis: {}, again: {},
  nocsp: { '/index.html': (s) => s.replace(/<meta http-equiv="Content-Security-Policy"[^>]*>/, '') },
  nosize: {},
  swlog: { '/sw.js': (s) => s.replace("const u = new URL(e.request.url);", "const u = new URL(e.request.url); if (/mediabunny|helper/.test(u.pathname)) console.log('SW sees', u.pathname, e.request.mode, e.request.destination, e.request.cache);") },
  nocache: { '/sw.js': (s) => s.replace("isBig(u.pathname) ? 'default' : 'no-cache'", "'no-cache'") },
  reloadopt: { '/sw.js': (s) => s.replace("isBig(u.pathname) ? 'default' : 'no-cache'", "'reload'") },
};
for (const [name, ch] of Object.entries(cases)) {
  const hits = [];
  const s = createServer(async (q, r) => { let p = q.url.split('?')[0]; if (p === '/') p = '/index.html'; hits.push(p); try { let b = await readFile('../site/dist' + p); if (ch[p]) b = ch[p](String(b)); r.writeHead(200, { 'content-type': T[extname(p)] || 'application/octet-stream' }); r.end(b); } catch { r.writeHead(404); r.end(); } });
  await new Promise((ok) => s.listen(0, '127.0.0.1', ok));
  const b = await webkit.launch(), pg = await b.newPage({ viewport: { width: 1280, height: 850 } }); pg.on('console', (m) => console.log('   c:', m.text().slice(0, 200)));
  pg.context().on('serviceworker', (w) => w.on?.('console', (m) => console.log('   sw:', m.text())));
  await pg.goto(`http://127.0.0.1:${s.address().port}/`); await pg.waitForTimeout(4000);
  console.log('==', name, 'isolated', await pg.evaluate(() => crossOriginIsolated));
  hits.length = 0;
  for (let i = 0; i < 3; i++) {
    const r = await pg.evaluate(() => new Promise((ok) => { const k = new Worker('/engine/helper.js', { type: 'module' }); k.onmessage = (e) => ok('ok ' + e.data.type); k.onerror = (e) => ok('ERROR ' + e.message); setTimeout(() => ok('silence'), 4000); }));
    console.log('worker', i, r, '| server', hits.join(' ')); hits.length = 0;
  }
  console.log('fetch', await pg.evaluate(async () => { const r = await fetch('/vendor/mediabunny.mjs'); const t = await r.arrayBuffer(); return [r.status, r.type, t.byteLength, ...['cross-origin-embedder-policy', 'cross-origin-resource-policy', 'content-type'].map((h) => r.headers.get(h))].join(' | '); }));
  for (const n of ['a', 'b']) {
    await pg.setInputFiles('#file', { name: n + '.mp4', mimeType: 'video/mp4', buffer: Buffer.from('hello') });
    await pg.waitForSelector('.trouble h1', { timeout: 15000 }).catch(() => {});
    console.log('page says:', await pg.textContent('.trouble h1').catch(() => '-'), '|', hits.join(' ')); hits.length = 0;
    await pg.evaluate(() => { location.hash = '#/'; }); await pg.waitForTimeout(500);
  }
  await b.close(); s.close();
}
