"""Works on finished boards: cut them into pages, fill covered spots, trim, judge what is still hidden."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .rgb import low, top


@dataclass
class Cut:
    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def w(self) -> int:
        return self.x1 - self.x0

    @property
    def h(self) -> int:
        return self.y1 - self.y0


def strokes(im: np.ndarray, seen: np.ndarray | None = None) -> np.ndarray:
    """Where there is writing or line art. Big pictures are judged at half size; that is plenty and four times faster."""
    h, w = im.shape[:2]
    if max(h, w) > 3000:
        half = (w // 2, h // 2)
        s = None if seen is None else cv2.resize(seen.astype(np.uint8), half, interpolation=cv2.INTER_NEAREST) > 0
        return cv2.resize(strokes(cv2.resize(im, half, interpolation=cv2.INTER_AREA), s).astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST) > 0
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY) if im.ndim == 3 else im
    m = (cv2.absdiff(g, cv2.medianBlur(g, 9) if min(g.shape) > 9 else g) > 26) | (cv2.absdiff(g, cv2.GaussianBlur(g, (0, 0), 7)) > 30)
    if seen is not None:
        m &= cv2.erode(seen.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    return m


def paper_color(im: np.ndarray, seen: np.ndarray) -> np.ndarray:
    """The colour most of the board has."""
    # every so many pixels is plenty; an odd step doesn't keep hitting the same columns
    n = max(1, np.count_nonzero(seen) // 200_000) | 1
    s = im.reshape(-1, 3)[::n][seen.ravel()[::n]]
    if len(s) == 0:
        s = im[seen]
    if len(s) == 0:
        return np.array([255, 255, 255], np.uint8)
    q = (s >> 3).astype(np.int32)
    key = (q[:, 0] << 10) | (q[:, 1] << 5) | q[:, 2]
    most = np.bincount(key).argmax()
    return np.median(s[key == most], 0).astype(np.uint8)


def margins(im: np.ndarray, seen: np.ndarray, view: tuple[float, float] | None = None) -> np.ndarray:
    """The flat grey or black area PDF viewers put around pages.

    It has no writing on it and reaches the rim of what we know of the board, which is how it differs from a dark box
    on a slide.
    """
    H, W = seen.shape
    f = max(1.0, max(H, W) / 1500)
    size = (max(1, round(W / f)), max(1, round(H / f)))
    vw, vh = (view[0] / f, view[1] / f) if view else size
    small = cv2.resize(im, size, interpolation=cv2.INTER_AREA)
    ok = cv2.resize(seen.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST) > 0
    m = _margin(small, ok)
    if not m.any():
        return np.zeros((H, W), bool)
    # pages are big. If only small pieces are left, these weren't margins but the background between panels
    cuts = _pieces(ok & ~m, strokes(small, ok), vw, vh)
    if not cuts or max(c.w * c.h for c in cuts) < 0.3 * vw * vh:
        return np.zeros((H, W), bool)
    return cv2.resize(m.astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST) > 0


def split(im: np.ndarray, seen: np.ndarray, view: tuple[float, float] | None = None) -> list[Cut]:
    """Finds the pages on a board, after `margins` were taken out. `view` is the size of one screen on this board."""
    H, W = seen.shape
    f = max(1.0, max(H, W) / 1500)
    sw, sh = max(1, round(W / f)), max(1, round(H / f))
    vw, vh = (view[0] / f, view[1] / f) if view else (sw, sh)
    small = cv2.resize(im, (sw, sh), interpolation=cv2.INTER_AREA)
    ok = cv2.resize(seen.astype(np.uint8), (sw, sh), interpolation=cv2.INTER_NEAREST) > 0
    if not ok.any():
        return []
    ink = strokes(small, ok)
    cuts = _pieces(ok & ~_gaps(small, ok, vh), ink, vw, vh)
    if len(cuts) > 1:  # a sliver of the next page
        big = [c for c in cuts if c.h > 0.22 * vh or c.w < 0.3 * vw]
        cuts = big or cuts
    out = [Cut(int(c.x0 * f), int(c.y0 * f), min(W, int(c.x1 * f) + 1), min(H, int(c.y1 * f) + 1)) for c in cuts]
    return sorted(out, key=lambda c: (round(c.y0 / max(1, 0.25 * H)), c.x0)) if out else [Cut(0, 0, W, H)]


def _pieces(page: np.ndarray, ink: np.ndarray, vw: float, vh: float) -> list[Cut]:
    page = cv2.morphologyEx(page.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(page, connectivity=4)
    marks = np.bincount(lab.ravel(), weights=ink.ravel(), minlength=n)
    cuts = [Cut(int(x), int(y), int(x + w), int(y + h)) for k, (x, y, w, h, a) in enumerate(st) if k and a > 0.006 * vw * vh and marks[k] >= max(30, 0.0004 * a)]
    # the last lines of a page that was never shown in full belong to what is written below them
    cuts.sort(key=lambda c: c.y0)
    i = 0
    while i < len(cuts):
        c = cuts[i]
        if c.h < 0.34 * vh:
            near = [d for d in cuts if d is not c and min(c.x1, d.x1) - max(c.x0, d.x0) > 0.3 * min(c.w, d.w) and max(d.y0 - c.y1, c.y0 - d.y1) < 0.05 * vh]
            if near:
                d = min(near, key=lambda d: d.h)
                if d.h < 0.75 * vh:
                    d.x0, d.y0, d.x1, d.y1 = min(c.x0, d.x0), min(c.y0, d.y0), max(c.x1, d.x1), max(c.y1, d.y1)
                    cuts.pop(i)
                    i = 0
                    continue
                if c.h < 0.12 * vh:
                    cuts.pop(i)
                    continue
        i += 1
    return cuts


def _margin(im: np.ndarray, ok: np.ndarray) -> np.ndarray:
    h, w = ok.shape
    out = np.zeros((h, w), bool)
    # only the outer edge counts: the hole left by a webcam picture is no edge of the screen
    ys, xs = np.where(ok.any(1))[0], np.where(ok.any(0))[0]
    if not len(ys):
        return out
    rim = np.zeros((h, w), bool)
    rim[ys[0] : ys[0] + 4], rim[ys[-1] - 3 : ys[-1] + 1], rim[:, xs[0] : xs[0] + 4], rim[:, xs[-1] - 3 : xs[-1] + 1] = True, True, True, True
    flat = (top(cv2.absdiff(im, cv2.blur(im, (3, 3)))) < 5) & ok
    rest = flat & rim & (low(im) < 242)  # white is paper, never a margin
    paper = paper_color(im, ok).astype(np.int16)
    if paper.sum() < 330 and np.median(im[ok]) < 110:  # a dark board, not a light page in a dark viewer
        rest &= top(np.abs(im.astype(np.int16) - paper)) > 12
    if rest.sum() < 0.04 * (h + w):
        return out
    c = paper_color(im, rest).astype(np.int16)
    if int(c.max() - c.min()) > 16 or c.max() > 238:  # margins are grey; coloured or nearly white areas belong to a slide
        return out
    m = (top(np.abs(im.astype(np.int16) - c)) < 10) & ok
    n, lab, st, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8), connectivity=4)
    hit = np.bincount(lab[rim & m], minlength=n)
    marks = _letters(im, ok)
    for k in range(1, n):
        _x, _y, bw, bh, a = st[k]
        band = (bw > 0.5 * w and bh < 0.12 * h) or (bh > 0.5 * h and bw < 0.2 * w)
        if not ((a > 0.004 * h * w and hit[k] > 0.2 * max(bw, bh)) or (band and a > 0.6 * bw * bh and hit[k] > 2)):
            continue
        part = lab == k
        around = cv2.dilate(part.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
        if sum(around[my, mx] for my, mx in marks) > 5 + a / 40000:  # there is writing on it
            continue
        out |= part
    if not out.any():
        return out
    grown = cv2.dilate(out.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    return grown & ok


def _gaps(im: np.ndarray, known: np.ndarray, vh: float) -> np.ndarray:
    """Thin dark lines right across a page: where one page of a document ends and the next begins."""
    out = np.zeros(known.shape, bool)
    if not known.any():
        return out
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.int16)
    paper = int(paper_color(im, known).astype(int).sum() // 3)
    dark = (np.abs(g - paper) > 110) & (top(im).astype(np.int16) - low(im) < 40) & known
    d, k = dark.sum(1), known.sum(1)
    # with a teacher in front, only a short piece of the gap may be known. That is enough if it starts at the rim
    w = known.shape[1]
    rim = max(3, int(0.03 * w))
    line = (d > 0.9 * k) & ((k > 0.3 * w) | ((k > 0.12 * w) & (dark[:, :rim].any(1) | dark[:, -rim:].any(1))))
    i, n = 0, len(line)
    while i < n:
        if not line[i]:
            i += 1
            continue
        j = i
        while j < n and line[j]:
            j += 1
        # paper has to start again right away; a title bar with white text on it is dark for longer
        next_to = [d[q] / k[q] for q in (i - 3, j + 2) if 0 <= q < n and k[q]]
        # a gap runs across everything we know. A time line ends before the page does, a title bar has white letters
        share = d[i:j] / k[i:j]
        if 2 <= j - i <= max(4, 0.08 * vh) and all(x < 0.4 for x in next_to) and (share.min() if j - i > 0.035 * vh else share.max()) > 0.97:
            out[max(0, i - 2) : j + 2] = True
        i = j
    return out


def _letters(im: np.ndarray, ok: np.ndarray) -> list[tuple[int, int]]:
    """Positions just outside every small stroke, e.g. next to each letter."""
    _n, _, st, _ = cv2.connectedComponentsWithStats(strokes(im, ok).astype(np.uint8))
    h, w = ok.shape
    out = []
    for x, y, bw, bh, a in st[1:]:
        if 3 <= bh <= 0.05 * h and bw <= 0.2 * w and a >= 6:
            out.append((min(h - 1, int(y + bh // 2)), max(0, int(x) - 2)))
    return out


def fill(im: np.ndarray, seen: np.ndarray) -> np.ndarray:
    """Continues the slide's own background under covered areas, row by row, so coloured panels keep straight edges."""
    if seen.all():
        return im
    h, w = seen.shape
    k = 8
    gh, gw = h // k + 1, w // k + 1
    pad = cv2.copyMakeBorder(im, 0, gh * k - h, 0, gw * k - w, cv2.BORDER_REPLICATE)
    ap = cv2.copyMakeBorder(seen.astype(np.uint8), 0, gh * k - h, 0, gw * k - w, cv2.BORDER_REPLICATE) > 0
    c = pad.reshape(gh, k, gw, k, 3).transpose(0, 2, 1, 3, 4).reshape(gh, gw, k * k, 3)
    m = ap.reshape(gh, k, gw, k).transpose(0, 2, 1, 3).reshape(gh, gw, k * k)
    paper = paper_color(im, seen)
    light = int(paper.astype(int).sum()) > 330
    lum = c.astype(np.int32).sum(3)
    pick = np.where(m, lum, -1).argmax(2) if light else np.where(m, lum, 1 << 20).argmin(2)
    s = np.take_along_axis(c, pick[:, :, None, None], 2)[:, :, 0].copy()
    s = cv2.medianBlur(s.astype(np.uint8), 9) if min(gh, gw) > 9 else s.astype(np.uint8)
    hole = cv2.dilate((m.mean(2) <= 0.9).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    f = s.copy()
    for y in range(gh):
        bad = np.where(hole[y])[0]
        if len(bad) == 0:
            continue
        good = np.where(~hole[y])[0]
        if len(good) == 0:
            f[y] = paper
            continue
        p = np.searchsorted(good, bad)
        left = np.where((p > 0)[:, None], s[y][good[np.maximum(p - 1, 0)]], paper)
        right = np.where((p < len(good))[:, None], s[y][good[np.minimum(p, len(good) - 1)]], paper)
        same = np.abs(left.astype(np.int16) - right).max(1) < 14
        near = np.abs(left.astype(np.int16) - paper).sum(1) <= np.abs(right.astype(np.int16) - paper).sum(1)
        f[y][bad] = np.where(same[:, None], left, np.where(near[:, None], left, right))
    up = cv2.resize(f, (gw * k, gh * k), interpolation=cv2.INTER_NEAREST)[:h, :w]
    soft = cv2.GaussianBlur((~seen).astype(np.float32), (0, 0), 1.2)[..., None]
    soft[~seen] = 1
    return (im * (1 - soft) + up * soft).astype(np.uint8)


def whiten(im: np.ndarray) -> np.ndarray:
    """Video noise on white paper becomes plain white: cleaner print, smaller file."""
    w = (low(im) >= 246) & (top(im).astype(np.int16) - low(im) < 8)
    out = im.copy()
    out[w] = 255
    return out


def clean_rim(im: np.ndarray, seen: np.ndarray) -> np.ndarray:
    """Drops leftovers of page gaps and frames that touch the border of a cut. Only thin grey lines qualify;
    a title bar at the top of a slide is thicker, or coloured."""
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.int16)
    paper = int(paper_color(im, seen).astype(int).sum() // 3)
    grey = top(im).astype(np.int16) - low(im) < 40
    off = np.abs(g - paper) * grey
    out = seen.copy()
    h, w = g.shape
    for axis, size, other in ((0, h, w), (1, w, h)):
        span = max(3, int(0.02 * size))
        for back in (False, True):
            bad = []
            for q in range(min(size, 2 * span)):
                i = size - 1 - q if back else q
                v = off[i][out[i]] if axis == 0 else off[:, i][out[:, i]]
                if len(v) > 0.25 * other and ((v > 110).mean() > 0.6 or (axis == 1 and (v > 28).mean() > 0.85)):
                    bad.append(i)
            last = min(size, 2 * span) - 1
            if not bad or len(bad) > span or (size - 1 - last if back else last) in bad:
                continue
            for i in bad:
                part = slice(max(0, i - 2), i + 3)
                if axis == 0:
                    out[part] = False
                else:
                    out[:, part] = False
    return out


def trim(im: np.ndarray, seen: np.ndarray, pad: float = 0.014) -> Cut:
    """The part with something on it, plus a little air."""
    h, w = seen.shape
    paper = paper_color(im, seen).astype(np.int16)
    m = ((top(np.abs(im.astype(np.int16) - paper)) > 26) & seen).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(m)
    s = w / 1920
    b = [st[k] for k in range(1, n) if st[k][4] > 110 * s * s]
    if not b:
        return Cut(0, 0, w, h)
    p = int(pad * max(w, 800))
    return Cut(max(0, min(q[0] for q in b) - p), max(0, min(q[1] for q in b) - p), min(w, max(q[0] + q[2] for q in b) + p), min(h, max(q[1] + q[3] for q in b) + p))


def cut_text(im: np.ndarray, seen: np.ndarray) -> tuple[float, list[tuple[int, int, int, int]]]:
    """Does writing run into a covered area? Returns a score (0 = nothing cut) and where.

    A covered patch of empty paper is harmless. Text that stops right at its rim is not.
    """
    h, w = seen.shape
    hole = (~seen).astype(np.uint8)
    rim = max(8, int(0.014 * w))  # text may run off the side of the picture; nobody is hiding that
    hole[:rim], hole[-rim:], hole[:, :rim], hole[:, -rim:] = 0, 0, 0, 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(hole)
    if n == 1:
        return 0.0, []
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    ink = (cv2.absdiff(g, cv2.GaussianBlur(g, (0, 0), max(3, w / 270))) > 34) & (cv2.erode(seen.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)
    spots, score = [], 0.0
    for k in range(1, n):
        x, _y, bw, bh, a = st[k]
        if a < 0.00025 * h * w or min(bw, bh) < 0.005 * w:
            continue
        part = (lab == k).astype(np.uint8)
        ring = (cv2.dilate(part, np.ones((2 * (w // 240) + 3,) * 2, np.uint8)) > 0) & seen
        # only count strokes left and right of the hole: lines of text run sideways
        side = (np.roll(part, w // 200, 1) | np.roll(part, -(w // 200), 1)) > 0
        hit = ring & ink & side
        rows = np.where(hit.any(1))[0]
        if len(rows) < max(4, h // 160):
            continue
        lines = 1 + int((np.diff(rows) > max(3, h // 130)).sum())
        long = len(rows) / h
        score += long
        spots.append((int(max(0, x)), int(rows.min()), int(min(w, x + bw)), int(rows.max()) + 1))
        score += 0.004 * lines
    return float(score), spots


def content(im: np.ndarray, seen: np.ndarray) -> float:
    """Share of the page that carries strokes."""
    return float(strokes(im, seen).mean())


def plates(im: np.ndarray, limit: float = 1.32) -> list[Cut]:
    """Splits a board that is too big to read on one sheet along its emptiest gutter."""
    h, w = im.shape[:2]
    t = text_height(im)
    if not t:
        return [Cut(0, 0, w, h)]
    # on A4 landscape (281 x 176 mm of space) letters should stay above 1.55 mm
    max_w, max_h = 281 * t / 1.55, 176 * t / 1.55
    out: list[Cut] = []

    def go(c: Cut, depth: int) -> None:
        over = min(max(c.w / max_w, 0.01), 9), min(max(c.h / max_h, 0.01), 9)
        need = max(min(over[0], 9), min(over[1], 9))
        if depth == 3 or need < limit:
            out.append(c)
            return
        axis = 1 if over[0] >= over[1] else 0
        g = _gutter(im[c.y0 : c.y1, c.x0 : c.x1], axis)
        if g is None:
            g = _gutter(im[c.y0 : c.y1, c.x0 : c.x1], 1 - axis)
            axis = 1 - axis
        if g is None:
            out.append(c)
            return
        if axis == 1:
            go(Cut(c.x0, c.y0, c.x0 + g, c.y1), depth + 1)
            go(Cut(c.x0 + g, c.y0, c.x1, c.y1), depth + 1)
        else:
            go(Cut(c.x0, c.y0, c.x1, c.y0 + g), depth + 1)
            go(Cut(c.x0, c.y0 + g, c.x1, c.y1), depth + 1)

    go(Cut(0, 0, w, h), 0)
    return out


def text_height(im: np.ndarray) -> float:
    """Typical height of a letter in pixels."""
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    soft = cv2.GaussianBlur(g, (0, 0), 12)
    # only the ink side of each edge, or the gaps between letters join them into one blob
    m = ((cv2.subtract(soft, g) if np.median(g) > 110 else cv2.subtract(g, soft)) > 40).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(m)
    if n < 20:
        return 0.0
    hh, ww = st[1:, 3], st[1:, 2]
    ok = (hh >= 7) & (hh <= 120) & (ww >= 3) & (ww < hh * 4) & (st[1:, 4] > 12)
    return float(np.percentile(hh[ok], 45)) if ok.sum() > 25 else 0.0


def _gutter(im: np.ndarray, axis: int) -> int | None:
    """Middle of the widest empty stripe near the centre, or None if text would be cut."""
    h, w = im.shape[:2]
    m = strokes(im)
    line = m.any(0) if axis == 1 else m.any(1)
    size = w if axis == 1 else h
    lo, hi = int(size * 0.25), int(size * 0.75)
    best, i = None, lo
    while i < hi:
        if line[i]:
            i += 1
            continue
        j = i
        while j < hi and not line[j]:
            j += 1
        if j - i >= 0.012 * size:
            score = (j - i) - 0.15 * abs((i + j) / 2 - size / 2)
            if best is None or score > best[0]:
                best = (score, (i + j) // 2)
        i = j
    return best[1] if best else None
