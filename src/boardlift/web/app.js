// Start page, progress page and routing. Plain modules, no build step.
import { $, $$, app, api, post, esc, clock, plural, toast, hush, fail, ask, saved, keep } from './kit.js';
import { review } from './review.js';

const STAGES = [['download', 'Getting the video'], ['read', 'Reading the video'], ['model', 'Getting the presenter model'], ['slides', 'Finding the slides'], ['clean', 'Removing the presenter'], ['match', 'Matching repeated slides'], ['stitch', 'Putting the boards together'], ['recover', 'Recovering hidden text'], ['erased', 'Looking for erased notes'], ['finish', 'Naming and sorting pages']];
// share of the total time, measured on an 8-hour lecture
const WEIGHT = { download: 18, read: 6, model: 1, slides: 11, clean: 11, match: 12, stitch: 17, recover: 16, erased: 6, finish: 2 };
const BUSY = ['working', 'queued', 'paused', 'new'];
const LOGO = '<button class="logo" data-home aria-label="Boardlift, all lectures">Board<em>lift</em></button>';
const opts = saved('options', { presenter: true, recover: true, erased: true, detail: 'balanced', gentle: false });
let view = null;

// ---- live events. After a lost connection the view reloads, because events may have been missed
let first = true;
const es = new EventSource('/api/events');
es.onmessage = e => view?.event?.(JSON.parse(e.data));
es.onopen = () => { if (!first) view?.reload?.(); first = false; };

async function route() {
  const id = decodeURIComponent(location.hash.slice(2));
  view?.leave?.();
  view = null;
  $$('dialog').forEach(d => d.remove());
  if (!id) { view = home(); return; }
  hush();
  try {
    const p = await api('/api/projects/' + id);
    const draw = BUSY.includes(p.status) ? working : p.list.length ? review : stopped;
    view = draw(p, { LOGO, go, route, remove, opts });
  } catch (e) { fail(e); location.hash = ''; }
}
function go(id) {
  const h = id ? '#/' + encodeURIComponent(id) : '#/';
  if (location.hash === h) route(); else location.hash = h;
}
addEventListener('hashchange', route);
document.addEventListener('click', e => { if (e.target.closest('[data-home]')) go(''); });

async function remove(p) {
  const ok = await ask('Delete this lecture?', `"${p.title}" with its pages, PDF and downloaded video will be deleted. A video file you chose yourself stays where it is.`, 'Delete');
  if (ok) api('/api/projects/' + p.id, { method: 'DELETE' }).then(() => go('')).catch(fail);
}

