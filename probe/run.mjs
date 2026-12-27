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
  const two = (list, wait = 0) => pg.evaluate(async ([list, wait]) => { const all = []; for (const what of list) { all.push(new Promise((ok) => { const w = new Worker('/engine/' + what + '.js', { type: 'module' }); w.onmessage = (e) => ok(typeof e.data === 'string' ? e.data : 'ok'); w.onerror = () => ok('ERR'); setTimeout(() => ok('silence'), 5000); })); if (wait) await new Promise((r) => setTimeout(r, wait)); } return (await Promise.all(all)).join(' , '); }, [list, wait]);
  const fresh = async () => { await pg.goto('about:blank'); await pg.goto(`http://127.0.0.1:${s.address().port}/`); await pg.waitForTimeout(2000); };
  for (const [l, w] of [[['helper', 'helper'], 0], [['helper', 'helper'], 5], [['helper', 'helper'], 30], [['boot', 'boot'], 0], [['boot', 'helper'], 0], [['helper', 'helper', 'helper', 'helper'], 0]]) { await fresh(); console.log('together', l.join('+'), w, ':', await two(l, w)); }
  // the page's own way of opening one, without the rest of the page
  for (const how of ['look once', 'look twice', 'look then look']) {
    await fresh();
    console.log(how, await pg.evaluate(async (how) => { const { look } = await import('/app/run.js'); const f = () => look(new File(['hello'], 'x.mp4')).then(() => 'fine', (e) => e.code); return how === 'look once' ? f() : how === 'look twice' ? (await Promise.all([f(), f()])).join() : [await f(), await f()].join(); }, how));
  }
  // while pictures are loading
  await fresh();
  console.log('with pictures', await pg.evaluate(async () => { for (const p of ['projector', 'sheet-pink']) { const i = new Image(); i.src = '/art/' + p + '.webp?' + Math.random(); document.body.append(i); } const w = new Worker('/engine/helper.js', { type: 'module' }); return new Promise((ok) => { w.onmessage = () => ok('ok'); w.onerror = () => ok('ERR'); }); }));
  await fresh();
  console.log('after a file input is used', await pg.evaluate(() => { document.body.innerHTML = '<input type=file id=q>'; }), await pg.setInputFiles('#q', { name: 'a.mp4', mimeType: 'video/mp4', buffer: Buffer.from('hello') }), await two(['helper']));
  await b.close(); s.close();
}
