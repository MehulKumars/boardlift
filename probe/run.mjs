import { webkit } from 'playwright';
import { createServer } from 'node:http';
const F = {
 '/': ['text/html', `<script type=module>await navigator.serviceWorker.register('/sw.js');await navigator.serviceWorker.ready;if(!crossOriginIsolated&&!sessionStorage.r){sessionStorage.r=1;setTimeout(()=>location.reload(),500)}</script>`],
 '/sw.js': ['text/javascript', `self.addEventListener('install',()=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
 self.addEventListener('fetch',e=>{const u=new URL(e.request.url);e.respondWith((async()=>{const r=await fetch(u.href,{cache:u.pathname.includes('def')?'default':'no-cache'});console.log('SW',u.pathname);const h=new Headers(r.headers);h.set('x-sw','1');h.set('Cross-Origin-Embedder-Policy','require-corp');h.set('Cross-Origin-Opener-Policy','same-origin');h.set('Cross-Origin-Resource-Policy','same-origin');return new Response(r.body,{status:r.status,headers:h})})())})`],
 '/none.js': ['text/javascript', `postMessage('ok none iso='+crossOriginIsolated)`],
 '/static-nc.js': ['text/javascript', `import {x} from '/a-nc.js';postMessage('ok '+x)`],
 '/static-def.js': ['text/javascript', `import {x} from '/a-def.js';postMessage('ok '+x)`],
 '/static-mjs.js': ['text/javascript', `import {x} from '/a-nc.mjs';postMessage('ok '+x)`],
 '/dyn.js': ['text/javascript', `import('/b-nc.js').then(m=>postMessage('ok '+m.x),e=>postMessage('no '+e))`],
 '/fetch.js': ['text/javascript', `fetch('/c-nc.js').then(async r=>postMessage('ok sw='+r.headers.get('x-sw')+' coep='+r.headers.get('cross-origin-embedder-policy')),e=>postMessage('no '+e))`],
 '/blob.js': ['text/javascript', `fetch('/c-nc.js').then(r=>r.blob()).then(b=>import(URL.createObjectURL(new Blob([b],{type:'text/javascript'})))).then(m=>postMessage('ok '+m.x),e=>postMessage('no '+e))`],
 '/nest.js': ['text/javascript', `const w=new Worker('/none.js',{type:'module'});w.onmessage=e=>postMessage('ok nested: '+e.data);w.onerror=e=>postMessage('no '+e.message)`],
 '/nestclassic.js': ['text/javascript', `const w=new Worker('/none.js');w.onmessage=e=>postMessage('ok nested: '+e.data);w.onerror=e=>postMessage('no '+e.message)`],
};
for (const f of ['/a-nc.js','/a-def.js','/a-nc.mjs','/b-nc.js','/c-nc.js']) F[f] = ['text/javascript', `export const x='${f}';`];
for (const headers of [false, true]) {
  const hits = [];
  const s = createServer((q, r) => { const p = q.url.split('?')[0], f = F[p]; hits.push(p + (q.headers['sec-fetch-dest'] ? ':' + q.headers['sec-fetch-dest'] : '')); r.writeHead(f ? 200 : 404, { 'content-type': f?.[0] || 'text/plain', ...(headers ? { 'cross-origin-embedder-policy': 'require-corp', 'cross-origin-opener-policy': 'same-origin' } : {}) }); r.end(f?.[1] || ''); });
  await new Promise((ok) => s.listen(0, '127.0.0.1', ok));
  const b = await webkit.launch(), pg = await b.newPage(); pg.on('console', (m) => console.log('   c:', m.text().slice(0, 200)));
  await pg.goto(`http://127.0.0.1:${s.address().port}/`); await pg.waitForTimeout(3000);
  console.log('== server headers', headers, 'version', b.version(), 'isolated', await pg.evaluate(() => crossOriginIsolated));
  for (const w of ['none','static-nc','static-def','static-mjs','dyn','fetch','blob','nest','nestclassic']) {
    hits.length = 0;
    const r = await pg.evaluate((w) => new Promise((ok) => { const k = new Worker('/' + w + '.js', { type: 'module' }); k.onmessage = (e) => ok(e.data); k.onerror = (e) => ok('ERROR ' + e.message); setTimeout(() => ok('silence'), 4000); }), w);
    console.log(w.padEnd(12), r, '| server saw', hits.join(' '));
  }
  await b.close(); s.close();
}
