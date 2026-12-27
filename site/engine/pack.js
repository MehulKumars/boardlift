// A small file system for Python that keeps its files on disk instead of in memory.
//
// Python believes it writes thousands of ordinary files. They all go into one file of the browser's private storage,
// because opening many of them would be slow, and a file only takes up memory while Python has it open.
// If the page is closed, the list of finished files lets the next visit carry on.
export class Pack {
  constructor(data, list) {
    this.data = data; this.list = list;
    this.end = 0; this.holes = []; this.later = [];
    this.files = new Map();
  }

  /** What an earlier visit left behind: [[path, offset, length], …] */
  restore() {
    try {
      const n = this.list.getSize();
      if (!n) return [];
      const b = new Uint8Array(n);
      this.list.read(b, { at: 0 });
      const all = JSON.parse(new TextDecoder().decode(b));
      const size = this.data.getSize();
      const ok = all.filter(([, at, len]) => at + len <= size);
      for (const [p, at, len] of ok) { this.files.set(p, [at, len]); this.end = Math.max(this.end, at + len); }
      return ok;
    } catch { return []; }
  }

  save(paths) {
    const b = new TextEncoder().encode(JSON.stringify(paths));
    this.data.flush();
    this.list.truncate(0);
    this.list.write(b, { at: 0 });
    this.list.flush();
    // space freed since the last list may only be used again now: the old list still pointed there
    this.holes.push(...this.later.splice(0));
  }

  write(bytes) {
    const n = bytes.length;
    let at = -1;
    const i = this.holes.findIndex(h => h[1] >= n);
    if (i >= 0) {
      const h = this.holes[i];
      at = h[0];
      if (h[1] === n) this.holes.splice(i, 1); else { h[0] += n; h[1] -= n; }
    } else { at = this.end; this.end += n; }
    let done = 0;
    try { done = this.data.write(bytes, { at }); } catch (e) { if (!/quota|space/i.test(`${e.name} ${e.message}`)) throw e; }
    if (done < n) { const e = new Error('No space left on device'); e.full = true; throw e; }
    return [at, n];
  }

  read([at, n]) {
    const b = new Uint8Array(n);
    this.data.read(b, { at });
    return b;
  }

  free(x) { if (x[1]) this.later.push([x[0], x[1]]); }
}

/** Mounts `pack` at `where`. Built on Emscripten's in-memory files: contents are loaded on open and put away on close. */
export function mount(FS, pack, where) {
  const MEM = FS.filesystems.MEMFS;
  const all = new Set();
  const file = (n) => {
    all.add(n);
    const o = n.stream_ops, a = n.node_ops;
    n.open_ = 0;
    n.stream_ops = {
      ...o,
      open(s) {
        if (n.away && !n.open_) { n.contents = pack.read(n.away); n.usedBytes = n.contents.length; }
        n.open_++;
        o.open?.(s);
      },
      write(s, ...r) { n.dirty = true; return o.write(s, ...r); },
      close(s) {
        o.close?.(s);
        if (--n.open_) return;
        if (n.dirty || !n.away) {
          const b = n.contents ? n.contents.subarray(0, n.usedBytes) : new Uint8Array(0);
          if (n.away) pack.free(n.away);
          // Python has to hear about a full disk as an ordinary error; anything else would bring it down
          try { n.away = pack.write(b); } catch (e) { n.away = null; n.contents = new Uint8Array(0); throw e.full ? new FS.ErrnoError(51) : e; }
          n.dirty = false;
        }
        n.contents = new Uint8Array(0);
      },
    };
    n.node_ops = {
      ...a,
      setattr(node, attr) {
        if (attr.size !== undefined && !n.open_) {
          if (attr.size === 0) { if (n.away) pack.free(n.away); n.away = null; n.contents = null; n.usedBytes = 0; n.dirty = true; }
          else if (n.away) { n.contents = pack.read(n.away); n.dirty = true; }
        }
        return a.setattr(node, attr);
      },
    };
    return n;
  };
  const dir = (n) => {
    const o = n.node_ops;
    n.node_ops = {
      ...o,
      mknod(p, name, mode, dev) { const x = o.mknod(p, name, mode, dev); if (FS.isDir(x.mode)) dir(x); else if (FS.isFile(x.mode)) file(x); return x; },
      unlink(p, name) { const x = FS.lookupNode(p, name); if (x.away) pack.free(x.away); all.delete(x); return o.unlink(p, name); },
      rename(x, to, name) {
        let old = null;
        try { old = FS.lookupNode(to, name); } catch { /* nothing there yet */ }
        if (old && old !== x) { if (old.away) pack.free(old.away); all.delete(old); }
        return o.rename(x, to, name);
      },
    };
    return n;
  };
  FS.mkdirTree(where);
  FS.mount({ ...MEM, mount: (m) => dir(MEM.mount(m)) }, {}, where);
  const found = pack.restore();
  for (const [path, at, len] of found) {
    const p = `${where}/${path}`;
    FS.mkdirTree(p.slice(0, p.lastIndexOf('/')));
    FS.close(FS.open(p, 'w'));
    const n = FS.lookupPath(p).node;
    if (n.away) pack.free(n.away);
    n.away = [at, len]; n.usedBytes = len; n.dirty = false;
  }
  return {
    found: found.length,
    save() {
      const out = [];
      for (const n of all) if (n.away && !n.open_) out.push([FS.getPath(n).slice(where.length + 1), ...n.away]);
      pack.save(out);
    },
  };
}
