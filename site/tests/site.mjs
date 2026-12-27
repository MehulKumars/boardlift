// Uses the website the way a visitor does, in a real browser: node tests/site.mjs [chromium|firefox|webkit]
// SITE=https://… tests a published site instead of site/dist. VIDEO is a short lecture made by demo/make_demo.py.
import { chromium, firefox, webkit } from 'playwright';
import { createServer } from 'node:http';
import { readFile, stat, writeFile, mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, extname, normalize } from 'node:path';

const name = process.argv[2] || process.env.BROWSER || 'chromium', dist = new URL('../dist/', import.meta.url).pathname, video = process.env.VIDEO;
if (!video) throw new Error('VIDEO is not set');
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.wasm': 'application/wasm', '.webp': 'image/webp', '.png': 'image/png', '.json': 'application/json', '.webmanifest': 'application/manifest+json', '.woff2': 'font/woff2' };
let site = process.env.SITE, server;
if (!site) {
  // like GitHub Pages: plain files, no special headers
  server = createServer(async (q, r) => {
    const f = join(dist, normalize(decodeURIComponent(new URL(q.url, 'http://x').pathname)).replace(/\/$/, '/index.html'));
    try { await stat(f); r.writeHead(200, { 'content-type': TYPES[extname(f)] || 'application/octet-stream' }); r.end(await readFile(f)); } catch { r.writeHead(404); r.end(); }
  });
  await new Promise((ok) => server.listen(0, '127.0.0.1', ok));
  site = `http://127.0.0.1:${server.address().port}/`;
}
const say = (...x) => console.log(`[${name}]`, ...x);
const check = (ok, what) => { if (!ok) throw new Error('failed: ' + what); say('ok', what); };
const dir = await mkdtemp(join(tmpdir(), 'boardlift-'));

const browser = await { chromium, firefox, webkit }[name].launch({ executablePath: process.env.BROWSER_PATH || undefined });
const ctx = await browser.newContext({ acceptDownloads: true, viewport: { width: 1280, height: 850 } });
const page = await ctx.newPage(), errors = [];
page.on('pageerror', (e) => errors.push(String(e)));
page.on('console', (m) => m.type() === 'error' && say('console:', m.text().slice(0, 300)));
try {
  await page.goto(site);
  await page.waitForTimeout(4000);
  say('shared memory:', await page.evaluate(() => crossOriginIsolated), 'stack switching:', await page.evaluate(() => 'Suspending' in WebAssembly), 'VideoDecoder:', await page.evaluate(() => typeof VideoDecoder));
  check((await page.title()).startsWith('Boardlift'), 'the home page opens');
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'nothing sticks out sideways');

  await writeFile(join(dir, 'notes.txt'), 'hello');
  await page.setInputFiles('#file', join(dir, 'notes.txt'));
  check((await page.textContent('#file-wrong')).includes('isn\'t a video'), 'a text file is turned away kindly');

  await writeFile(join(dir, 'broken.mp4'), 'hello');
  await page.setInputFiles('#file', join(dir, 'broken.mp4'));
  await page.waitForSelector('.trouble h1');
  check((await page.textContent('.trouble h1')).includes('no video'), 'a broken video is explained');

  await page.goto(site + '#/');
  await page.setInputFiles('#file', video);
  await page.waitForSelector('#screen .go:enabled, .trouble', { timeout: 60000 });
  if (await page.$('.trouble')) {
    const t = await page.textContent('.trouble');
    // test builds of some browsers come without H.264; real ones have it
    if (/can't play this video/.test(t)) { say('this test browser has no decoder for the video, stopping here'); process.exitCode = 0; }
    else throw new Error(t);
  } else {
    const people = page.locator('.sw input').first();
    // taking the teacher out is slow without a graphics card, so one browser does it for all
    const out = name === 'chromium';
    if (await people.isChecked() !== out) await people.setChecked(out);
    await page.click('#screen .go');
    await page.waitForFunction(() => location.hash.startsWith('#/lecture/') || document.querySelector('.trouble'), null, { timeout: 900000 });
    if (await page.$('.trouble')) throw new Error(await page.textContent('.trouble'));
    await page.waitForSelector('.film button');
    const n = await page.locator('.film button').count();
    check(n >= 2 && n <= 9, `pages were made (${n})`);
    check((await page.locator('.film').textContent()).length > 10, 'pages have names');
    if (out) {
      // the drawn teacher wears dark blue; hardly anything else in the lecture does
      const blue = await page.evaluate(async () => {
        let most = 0;
        for (const i of document.querySelectorAll('.film img')) {
          await i.decode();
          const c = new OffscreenCanvas(i.naturalWidth, i.naturalHeight), g = c.getContext('2d');
          g.drawImage(i, 0, 0);
          const d = g.getImageData(0, 0, c.width, c.height).data;
          let n = 0;
          for (let k = 0; k < d.length; k += 4) if (Math.abs(d[k] - 54) < 14 && Math.abs(d[k + 1] - 69) < 14 && Math.abs(d[k + 2] - 98) < 16) n++;
          most = Math.max(most, n * 4 / d.length);
        }
        return most;
      });
      check(blue < 0.01, `the teacher is gone (${(blue * 100).toFixed(2)}% left)`);
    }
    await page.click('[data-k=compare]');
    await page.waitForSelector('.cmp img');
    await page.click('#screen header .go');
    await page.waitForSelector('.leaf img');
    const [d] = await Promise.all([page.waitForEvent('download', { timeout: 180000 }), page.click('#screen main .go')]);
    const pdf = await readFile(await d.path());
    check(pdf.subarray(0, 5).toString() === '%PDF-' && pdf.length > 30000, `the PDF was saved (${Math.round(pdf.length / 1000)} KB)`);
    await page.goto(site + '#/');
    await page.waitForSelector('#shelf a');
    check(true, 'the lecture is kept on this device');
  }
  check(!errors.length, `no errors on the page ${errors.join(' ')}`);
} catch (e) {
  await page.screenshot({ path: `problem-${name}.png` }).catch(() => {});
  console.error(e);
  process.exitCode = 1;
} finally { await browser.close(); server?.close(); }
