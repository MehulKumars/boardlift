"""Paints all views of a board onto one canvas: final writing, sharpest zoom, nobody in front."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .register import Board
from .rgb import top
from .segment import Run
from .views import ViewStore, tidy

MAX_AREA = 45e6  # pixels per canvas; about 135 MB
MAX_SIDE = 16000


@dataclass
class Canvas:
    im: np.ndarray
    seen: np.ndarray
    z: float  # canvas pixels per board unit
    x0: float
    y0: float

    def place(self, b: Board, k: int) -> tuple[float, float, float]:
        """View k on the canvas: scale, left, top."""
        return b.s[k] * self.z, (b.t[k][0] - self.x0) * self.z, (b.t[k][1] - self.y0) * self.z


def compose(b: Board, runs: list[Run], store: ViewStore, size: tuple[int, int], overlays: dict[int, np.ndarray], skip: set[int] | None = None) -> Canvas | None:
    W, H = size
    idx = [k for k, v in enumerate(b.views) if not skip or v not in skip]
    if not idx:
        return None
    good = [k for k in idx if runs[b.views[k]].steady] or [max(idx, key=lambda k: runs[b.views[k]].seconds)]
    weak = [k for k in idx if k not in good]
    s, t = b.s, b.t
    z = min(max(1.0, 1 / s[good].min()), 2.2)
    x0, y0 = t[idx][:, 0].min(), t[idx][:, 1].min()
    bw, bh = (t[idx][:, 0] + W * s[idx]).max() - x0, (t[idx][:, 1] + H * s[idx]).max() - y0
    z = min(z, MAX_SIDE / max(bw, bh), (MAX_AREA / (bw * bh)) ** 0.5)
    CW, CH = int(bw * z) + 1, int(bh * z) + 1
    edge = max(4, W // 210)
    sheets: dict[int, tuple] = {}

    def sheet(k: int) -> tuple[int, int, int, int, np.ndarray, np.ndarray]:
        if k in sheets:
            return sheets[k]
        v = b.views[k]
        im, seen = store.load(v)
        ov = overlays.get(runs[v].layout)
        if ov is not None:
            seen &= ~ov
        seen = tidy(im, tidy(im, seen))
        a = seen.astype(np.uint8) * 255
        a[:edge], a[-edge:], a[:, :edge], a[:, -edge:] = 0, 0, 0, 0
        a = cv2.erode(a, np.ones((5, 5), np.uint8))
        f = s[k] * z
        px, py = (t[k][0] - x0) * z, (t[k][1] - y0) * z
        X, Y = int(np.floor(px)), int(np.floor(py))
        w, h = min(int(W * f) + 2, CW - X), min(int(H * f) + 2, CH - Y)
        src = im
        if f < 0.75:  # shrink properly first, or thin strokes break up
            sw, sh = max(1, round(W * f)), max(1, round(H * f))
            src = cv2.resize(im, (sw, sh), interpolation=cv2.INTER_AREA)
            M = np.float32([[W * f / sw, 0, px - X], [0, H * f / sh, py - Y]])
        else:
            M = np.float32([[f, 0, px - X + (f - 1) / 2], [0, f, py - Y + (f - 1) / 2]])
        I = cv2.warpAffine(src, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        Ma = np.float32([[f, 0, px - X + (f - 1) / 2], [0, f, py - Y + (f - 1) / 2]])
        A = cv2.warpAffine(a, Ma, (w, h), flags=cv2.INTER_NEAREST) > 0
        r = (X, Y, w, h, I, A)
        if len(idx) <= 3:
            sheets[k] = r
        return r

    def spot(k: int) -> tuple[slice, slice]:
        """Where view k lands on the canvas, known without loading it."""
        X, Y = int(np.floor((t[k][0] - x0) * z)), int(np.floor((t[k][1] - y0) * z))
        return slice(Y, min(int(H * s[k] * z) + 2 + Y, CH)), slice(X, min(int(W * s[k] * z) + 2 + X, CW))

    F = np.full((CH, CW, 3), 255, np.uint8)
    K = np.zeros((CH, CW), bool)
    S = np.zeros((CH, CW), np.float32)
    # newest first: the final state of the board wins, and views that are completely painted over are never even loaded
    for k in reversed(good):
        if np.count_nonzero(~K[spot(k)]) < 400:
            continue
        X, Y, w, h, I, A = sheet(k)
        new = A & ~K[Y : Y + h, X : X + w]
        F[Y : Y + h, X : X + w][new] = I[new]
        S[Y : Y + h, X : X + w][new] = 1 / s[k]
        K[Y : Y + h, X : X + w] |= A
    O = F
    dens = 1 / s[good]
    if dens.max() > dens.min() * 1.03:
        O = F.copy()
        tried = np.zeros((CH, CW), np.uint8)
        for k in sorted(good, key=lambda k: s[k]):  # then swap in closer zooms, closest first, wherever they show the same thing
            d = 1 / s[k]
            here = spot(k)
            if np.count_nonzero((S[here] < d * 0.97) & K[here] & (tried[here] < 4)) < 0.004 * W * H * (s[k] * z) ** 2:
                continue
            X, Y, w, h, I, A = sheet(k)
            so = S[Y : Y + h, X : X + w]
            up = A & (so < d * 0.97)
            if not up.any():
                continue
            # compared at the size of the coarsest view; finer than that they can't agree anyway
            q = max(1.0, z / dens.min())
            lo = (max(2, int(w / q)), max(2, int(h / q)))
            a, c = (cv2.GaussianBlur(cv2.resize(p, lo, interpolation=cv2.INTER_AREA), (0, 0), 1.1) for p in (I, F[Y : Y + h, X : X + w]))
            bad = cv2.morphologyEx((top(cv2.absdiff(a, c)) > 60).astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
            bad = cv2.dilate(bad, np.ones((int(14 * z / q) | 1,) * 2, np.uint8))
            u = up & (cv2.resize(bad, (w, h), interpolation=cv2.INTER_NEAREST) == 0)
            O[Y : Y + h, X : X + w][u] = I[u]
            so[u] = d
            tried[Y : Y + h, X : X + w][up & ~u] += 1
    # views that were on screen only for a moment may fill holes, nothing more
    fill, cnt = None, np.zeros((CH, CW), np.uint8)
    for k in sorted(weak, key=lambda k: s[k]):
        X, Y, w, h, I, A = sheet(k)
        if cv2.Laplacian(cv2.cvtColor(I, cv2.COLOR_BGR2GRAY), cv2.CV_32F).var() < 20:  # blurred: caught mid-scroll
            continue
        u = (cv2.erode(A.astype(np.uint8), np.ones((17, 17), np.uint8)) > 0) & ~K[Y : Y + h, X : X + w]
        if u.sum() < 50:
            continue
        if fill is None:
            fill = O.copy()
        g, c = fill[Y : Y + h, X : X + w], cnt[Y : Y + h, X : X + w]
        first = u & (c == 0)
        g[first] = I[first]
        again = u & (c > 0) & (top(cv2.absdiff(g, I)) > 45) & (I.astype(np.int32).sum(2) > g.astype(np.int32).sum(2))
        g[again] = I[again]
        c[u] += 1
    if fill is not None:
        u = cnt > 0
        O[u] = fill[u]
        K |= u
    return Canvas(O, K, z, float(x0), float(y0))
