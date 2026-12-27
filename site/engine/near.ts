@inline function dot(p: usize, q: usize): i32 {
  let s = i32x4.dot_i16x8_s(v128.load(p), v128.load(q));
  let t = i32x4.dot_i16x8_s(v128.load(p, 16), v128.load(q, 16));
  for (let o: usize = 32; o < 256; o += 32) {
    s = i32x4.add(s, i32x4.dot_i16x8_s(v128.load(p + o), v128.load(q + o)));
    t = i32x4.add(t, i32x4.dot_i16x8_s(v128.load(p + o, 16), v128.load(q + o, 16)));
  }
  s = i32x4.add(s, t);
  return i32x4.extract_lane(s, 0) + i32x4.extract_lane(s, 1) + i32x4.extract_lane(s, 2) + i32x4.extract_lane(s, 3);
}

// For every row of A: the best and second best dot product with the rows of B. 128 values per row, 16-bit.
export function near(a: usize, n: i32, b: usize, m: i32, out: usize): void {
  for (let i = 0; i < n; i++) {
    const p = a + (<usize>i << 8);
    let s0 = i32.MIN_VALUE, s1 = i32.MIN_VALUE, k = 0;
    for (let j = 0; j < m; j++) {
      const q = b + (<usize>j << 8);
      const v = dot(p, q);
      if (v > s0) { s1 = s0; s0 = v; k = j; } else if (v > s1) s1 = v;
    }
    const r = out + <usize>i * 12;
    store<i32>(r, k); store<i32>(r, s0, 4); store<i32>(r, s1, 8);
  }
}

// How many rows of view i have at least one alike row in each later view. `start` holds where each view begins in the bank.
export function votes(bank: usize, start: usize, n: i32, i: i32, least: i32, out: usize): void {
  memory.fill(out, 0, <usize>n << 2);
  const a = load<i32>(start + (<usize>i << 2)), b = load<i32>(start + (<usize>(i + 1) << 2));
  for (let v = i + 1; v < n; v++) {
    const from = bank + (<usize>load<i32>(start + (<usize>v << 2)) << 8), to = bank + (<usize>load<i32>(start + (<usize>(v + 1) << 2)) << 8);
    let c = 0;
    for (let k = a; k < b; k++) {
      const p = bank + (<usize>k << 8);
      for (let q = from; q < to; q += 256) if (dot(p, q) > least) { c++; break; }
    }
    store<i32>(out + (<usize>v << 2), c);
  }
}
