import { webkit } from 'playwright';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { extname } from 'node:path';
const T = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.wasm': 'application/wasm', '.webp': 'image/webp', '.json': 'application/json', '.woff2': 'font/woff2' };
const BOOT = `const c = async () => { const r = await fetch('/version-check.js?' + Math.random()).catch(() => null); const sw = r?.headers.get('cross-origin-embedder-policy') ? 'sw' : 'NOSW'; let m; try { await import('../vendor/mediabunny.mjs'); m = 'imp'; } catch (e) { m = 'BLOCKED'; } let m2 = ''; if (m === 'BLOCKED') { await new Promise((r) => setTimeout(r, 500)); try { await import('../vendor/mediabunny.mjs?2'); m2 = '+laterok'; } catch { m2 = '+still'; } } postMessage(sw + '/' + m + m2); }; c();`;
const cases = {
  asis: {},
};
for (const [name, ch] of Object.entries(cases)) {
  const hits = [];
  const s = createServer(async (q, r) => { let p = q.url.split('?')[0]; if (p === '/') p = '/index.html'; hits.push(p); try { let b = p === '/engine/boot.js' ? BOOT : await readFile('../site/dist' + p); if (ch[p]) b = ch[p](String(b)); r.writeHead(200, { 'content-type': T[extname(p)] || 'application/octet-stream' }); r.end(b); } catch { r.writeHead(404); r.end(); } });
  await new Promise((ok) => s.listen(0, '127.0.0.1', ok));
  const b = await webkit.launch(), pg = await b.newPage({ viewport: { width: 1280, height: 850 } }); pg.on('console', (m) => console.log('   c:', m.text().slice(0, 200)));
  pg.context().on('serviceworker', (w) => w.on?.('console', (m) => console.log('   sw:', m.text())));
  await pg.goto(`http://127.0.0.1:${s.address().port}/`); await pg.waitForTimeout(4000);
  console.log('==', name, 'isolated', await pg.evaluate(() => crossOriginIsolated));
  hits.length = 0;
  const go = (what = 'boot') => pg.evaluate((what) => new Promise((ok) => { const w = new Worker('/engine/' + what + '.js', { type: 'module' }); w.onmessage = (e) => ok(typeof e.data === 'string' ? e.data : 'ok'); w.onerror = () => ok('ERR'); setTimeout(() => ok('silence'), 5000); }), what);
  const step = async (n, f) => { if (f) await pg.evaluate(f); await pg.waitForTimeout(600); console.log(n.padEnd(34), await pg.evaluate(() => location.hash), await go(), await go('helper')); };
  await step('start');
  await step('hash #zz (no screen change)', () => { history.replaceState(null, '', '#zz'); });
  await step('replaceState back', () => { history.replaceState(null, '', '/'); });
  await step('pushState #yy', () => { history.pushState(null, '', '#yy'); });
  await step('pushState back to /', () => { history.pushState(null, '', '/'); });
  await step('location.hash = #xx', () => { location.hash = '#xx'; });
  await step('replaceState / again', () => { history.replaceState(null, '', '/'); });
  await pg.goto(pg.url().split('#')[0] + '#/'); await pg.reload(); await pg.waitForTimeout(3000);
  await step('fresh load with #/');
  await pg.goto('about:blank'); await pg.goto(`http://127.0.0.1:${s.address().port}/`); await pg.waitForTimeout(2500);
  await step('fresh load without');
  await pg.setInputFiles('#file', { name: 'a.mp4', mimeType: 'video/mp4', buffer: Buffer.from('hello') });
  await pg.waitForSelector('.trouble h1', { timeout: 15000 }).catch(() => {});
  console.log('page says:', await pg.textContent('.trouble h1').catch(() => '-'));
  await step('after file a');
  await step('after file a, back', () => { history.replaceState(null, '', '/'); });
  await b.close(); s.close();
}
