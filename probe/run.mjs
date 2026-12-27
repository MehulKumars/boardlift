import { webkit } from 'playwright';
import { createServer } from 'node:http';
import { readFileSync } from 'node:fs';
const S = '../site/', bunny = readFileSync(S + 'node_modules/mediabunny/dist/bundles/mediabunny.min.mjs');
const sw0 = readFileSync(S + 'sw.js', 'utf8');
const SW = {
  real: sw0,
  nocache: sw0.replace("isBig(u.pathname) ? 'default' : 'no-cache'", "'no-cache'"),
  noput: sw0.replace("if (r.ok) {", "if (false) {"),
  buffered: sw0.replace("function shared(r) {", "async function shared(r) {").replace("new Response(r.body,", "new Response(await r.arrayBuffer(),"),
};
const page0 = `<script type=module>await navigator.serviceWorker.register('/sw.js');await navigator.serviceWorker.ready;if(!crossOriginIsolated&&!sessionStorage.r){sessionStorage.r=1;setTimeout(()=>location.reload(),500)}</script>`;
const F = { '/': ['text/html', page0], '/vendor/mediabunny.mjs': ['text/javascript', bunny], '/engine/helper.js': ['text/javascript', readFileSync(S + 'engine/helper.js')],
 '/engine/only.js': ['text/javascript', `import * as M from '../vendor/mediabunny.mjs';postMessage('ok '+Object.keys(M).length)`],
 '/engine/small.js': ['text/javascript', `import {x} from '../vendor/s.mjs';postMessage('ok '+x)`], '/vendor/s.mjs': ['text/javascript', `export const x='s'`],
 '/engine/dyn.js': ['text/javascript', `import('../vendor/mediabunny.mjs').then(m=>postMessage('ok '+Object.keys(m).length),e=>postMessage('no '+e))`] };
for (const [name, code] of Object.entries(SW)) {
  F['/sw.js'] = ['text/javascript', code.replace('__BUILD__', 'x').replace('__BIG__', 'y')];
  const hits = [];
  const s = createServer((q, r) => { const p = q.url.split('?')[0], f = F[p]; hits.push(p); r.writeHead(f ? 200 : 404, { 'content-type': f?.[0] || 'text/plain' }); r.end(f?.[1] || ''); });
  await new Promise((ok) => s.listen(0, '127.0.0.1', ok));
  const b = await webkit.launch(), pg = await b.newPage(); pg.on('console', (m) => console.log('   c:', m.text().slice(0, 160)));
  await pg.goto(`http://127.0.0.1:${s.address().port}/`); await pg.waitForTimeout(2500);
  console.log('==', name, 'isolated', await pg.evaluate(() => crossOriginIsolated));
  for (const w of ['small', 'small', 'only', 'only', 'dyn', 'helper', 'helper']) {
    hits.length = 0;
    const r = await pg.evaluate((w) => new Promise((ok) => { const k = new Worker('/engine/' + w + '.js', { type: 'module' }); k.onmessage = (e) => ok(typeof e.data === 'string' ? e.data : 'ok ' + e.data.type); k.onerror = (e) => ok('ERROR ' + e.message); setTimeout(() => ok('silence'), 4000); }), w);
    console.log(w.padEnd(8), r, '| server saw', hits.join(' '));
  }
  await b.close(); s.close();
}
