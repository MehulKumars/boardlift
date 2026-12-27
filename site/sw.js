// Three jobs: keep the site working without internet, keep the big files so they download only once, and send the two
// headers that let the engine's parts share memory (GitHub Pages can't be told to send them).
const APP = 'boardlift-__BUILD__', BIG = 'boardlift-big-__BIG__';
const isBig = (p) => p.includes('/vendor/') && !p.endsWith('/boardlift.zip');

self.addEventListener('install', (e) => { e.waitUntil(self.skipWaiting()); });
self.addEventListener('activate', (e) => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k.startsWith('boardlift-') && k !== APP && k !== BIG) await caches.delete(k);
    await self.clients.claim();
  })());
});

function shared(r) {
  if (!r || r.type === 'opaque' || r.type === 'opaqueredirect' || r.status === 0) return r;
  const h = new Headers(r.headers);
  h.set('Cross-Origin-Embedder-Policy', 'require-corp');
  h.set('Cross-Origin-Opener-Policy', 'same-origin');
  h.set('Cross-Origin-Resource-Policy', 'same-origin');
  return new Response(r.body, { status: r.status, statusText: r.statusText, headers: h });
}

self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || !u.href.startsWith(self.registration.scope)) return;
  e.respondWith((async () => {
    const key = u.origin + u.pathname;
    const c = await caches.open(isBig(u.pathname) ? BIG : APP);
    const have = await c.match(key);
    if (isBig(u.pathname) && have) return shared(have);
    try {
      // `no-cache` asks the server whether the file changed, so nobody is stuck on an old version
      const r = await fetch(key, { cache: isBig(u.pathname) ? 'default' : 'no-cache' });
      if (r.ok) { const copy = r.clone(); e.waitUntil(c.put(key, copy).catch(() => {})); return shared(r); }
      return shared(have || r);
    } catch (err) {
      const page = have || (e.request.mode === 'navigate' && await c.match(self.registration.scope));
      if (page) return shared(page);
      throw err;
    }
  })());
});
