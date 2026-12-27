// Finished lectures, kept in the browser's own database. If that isn't allowed, they live until the page is closed.
let db = null;
const mem = { lectures: new Map(), pictures: new Map() };

function open() {
  db ??= new Promise((ok) => {
    let r;
    try { r = indexedDB.open('boardlift', 1); } catch { return ok(null); }
    r.onupgradeneeded = () => { r.result.createObjectStore('lectures', { keyPath: 'id' }); r.result.createObjectStore('pictures'); };
    r.onsuccess = () => { r.result.onversionchange = () => r.result.close(); ok(r.result); };
    r.onerror = r.onblocked = () => ok(null);
  });
  return db;
}

async function tx(names, mode, fn) {
  const d = await open();
  if (!d) throw new Error('no database');
  return new Promise((ok, no) => {
    const t = d.transaction(names, mode);
    let out;
    t.oncomplete = () => ok(out?.result);
    t.onerror = t.onabort = () => no(t.error || new Error('aborted'));
    out = fn(...names.map((n) => t.objectStore(n)));
  });
}
const range = (id) => IDBKeyRange.bound([id, ''], [id, '\uffff']);

/** Returns false when the lecture could only be kept in memory. */
export async function save(lecture, pictures) {
  mem.lectures.set(lecture.id, lecture);
  try {
    if (pictures) await tx(['lectures', 'pictures'], 'readwrite', (l, p) => { for (const [n, b] of pictures) p.put(b, [lecture.id, n]); return l.put(lecture); });
    else await tx(['lectures'], 'readwrite', (l) => l.put(lecture));
    return true;
  } catch (e) {
    console.warn('store', e);
    if (pictures) for (const [n, b] of pictures) mem.pictures.set(lecture.id + '/' + n, b);
    return false;
  }
}

export async function all() {
  const m = new Map(mem.lectures);
  try { for (const l of await tx(['lectures'], 'readonly', (l) => l.getAll())) m.set(l.id, l); } catch { /* memory only */ }
  return [...m.values()].sort((a, b) => b.created - a.created);
}
export async function load(id) {
  try { return await tx(['lectures'], 'readonly', (l) => l.get(id)) || mem.lectures.get(id); } catch { return mem.lectures.get(id); }
}
export async function picture(id, name) {
  const m = mem.pictures.get(id + '/' + name);
  if (m) return m;
  try { return await tx(['pictures'], 'readonly', (p) => p.get([id, name])); } catch { return undefined; }
}
export async function remove(id) {
  mem.lectures.delete(id);
  for (const k of [...mem.pictures.keys()]) if (k.startsWith(id + '/')) mem.pictures.delete(k);
  try { await tx(['lectures', 'pictures'], 'readwrite', (l, p) => { p.delete(range(id)); return l.delete(id); }); } catch { /* wasn't there */ }
}

/** Asks the browser not to throw the lectures away when space gets tight. */
export const protect = () => navigator.storage?.persist?.().catch(() => false);

export async function room() {
  try { const e = await navigator.storage.estimate(); return e.quota - e.usage; } catch { return Infinity; }
}
/** Unfinished work of an earlier visit. */
export async function clearWork() {
  try { await (await navigator.storage.getDirectory()).removeEntry('work', { recursive: true }); } catch { /* nothing there */ }
}
