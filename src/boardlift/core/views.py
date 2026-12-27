"""One clean picture per run: the newest writing, with the presenter voted out."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .job import Job
from .media import Video, bgr, window
from .presenter import Masker
from .rgb import low, top
from .segment import Layout, Run, Samples


class ViewStore:
    """Clean views on disk: colour as JPEG, coverage as PNG (255 = board visible there at least once)."""

    def __init__(self, d: Path):
        self.d = d
        d.mkdir(parents=True, exist_ok=True)

    def save(self, k: int, im: np.ndarray, seen: np.ndarray) -> None:
        cv2.imwrite(str(self.d / f"{k:05d}.jpg"), im, [cv2.IMWRITE_JPEG_QUALITY, 95])
        cv2.imwrite(str(self.d / f"{k:05d}.png"), seen.astype(np.uint8) * 255)

    def has(self, k: int) -> bool:
        return (self.d / f"{k:05d}.png").is_file()  # written last

    def load(self, k: int) -> tuple[np.ndarray, np.ndarray]:
        im = cv2.imread(str(self.d / f"{k:05d}.jpg"))
        m = cv2.imread(str(self.d / f"{k:05d}.png"), cv2.IMREAD_GRAYSCALE)
        if im is None or m is None:
            raise FileNotFoundError(self.d / f"{k:05d}")
        return im, m > 127


def build(runs: list[Run], s: Samples, layouts: list[Layout], masker: Masker | None, store: ViewStore, job: Job) -> None:
    def one(r: Run) -> None:
        job.tick()
        if store.has(r.id):  # finished before the work was interrupted
            return
        lay = layouts[r.layout]
        ims = [s.load(i) for i in r.frames]
        H, W = ims[0].shape[:2]
        box = lay.box((H, W))
        if box is None:
            store.save(r.id, ims[-1], np.ones((H, W), bool) if lay.overlay is None else ~lay.overlay)
            return
        masks = [masker(im, box) if masker else np.zeros((H, W), bool) for im in ims]
        if lay.overlay is not None:
            masks = [m | lay.overlay for m in masks]
        store.save(r.id, *_vote(ims, masks, box))

    job.map(one, runs, workers=min(job.workers, 6))


def _vote(ims: list[np.ndarray], masks: list[np.ndarray], box: tuple[int, int, int, int]) -> tuple[np.ndarray, np.ndarray]:
    """The newest frame wins wherever the board is visible. Near the presenter, frames must agree with each other,
    so a hand the mask missed in one frame doesn't end up on the page."""
    x0, y0, x1, y1 = box
    out, seen = ims[-1].copy(), ~masks[-1]
    if len(ims) == 1:
        return out, seen
    grow = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    hide = np.stack([cv2.dilate(m[y0:y1, x0:x1].astype(np.uint8), grow) > 0 for m in masks])
    part = np.stack([im[y0:y1, x0:x1] for im in ims])
    count = (~hide).sum(0)
    med, lo, hi = _stats(part, hide)
    differ = top(hi.astype(np.int16) - lo) > 45
    best = np.where((count >= 3)[..., None], med, np.where(((count == 2) & differ)[..., None], hi, med))
    new, nh = part[-1], hide[-1]
    odd = ~nh & (count >= 3) & (top(np.abs(med.astype(np.int16) - new)) > 40)
    ghost = np.zeros_like(nh)
    if odd.any():  # only blobs that touch the presenter are suspicious; new writing elsewhere is welcome
        c = cv2.morphologyEx(odd.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        _n, lab, st, _ = cv2.connectedComponentsWithStats(c)
        near = cv2.dilate(nh.astype(np.uint8), np.ones((25, 25), np.uint8)) > 0
        for i in np.unique(lab[near & (c > 0)]):
            if i and st[i][4] > 400:
                ghost |= lab == i
        ghost = cv2.dilate(ghost.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    use = ~nh & ~ghost
    out[y0:y1, x0:x1] = np.where(use[..., None], new, best)
    seen[y0:y1, x0:x1] = use | (count > 0)
    return out, seen


def _stats(part: np.ndarray, hide: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Median, minimum and maximum over the frames where a pixel is visible. Covered everywhere gives white.

    Sorting small integers with a sentinel is ten times faster than NumPy's nan-aware median.
    """
    _n, h, w, _ = part.shape
    med, lo, hi = (np.full((h, w, 3), 255, np.uint8) for _ in range(3))
    for y in range(0, h, 64):
        hid = hide[:, y : y + 64]
        p = part[:, y : y + 64].astype(np.uint16)
        p[hid] = 999
        p.sort(axis=0)
        c = (~hid).sum(0)
        for dst, i in ((lo, np.zeros_like(c)), (med, np.maximum(c - 1, 0) // 2), (hi, np.maximum(c - 1, 0))):
            v = np.take_along_axis(p, np.broadcast_to(i[None, ..., None], (1, *i.shape, 3)), 0)[0]
            dst[y : y + 64] = np.where((c > 0)[..., None], v, 255)
    return med, lo, hi


def recover(video: Video, runs: list[Run], layouts: list[Layout], masker: Masker, store: ViewStore, job: Job, budget: float, fps: float = 4.0, keep: int = 9) -> int:
    """Looks much closer at the views of one board for moments when the presenter leans away. Returns newly seen pixels.

    Reading every second again would take as long as the rest of the work, so a budget of seconds is spread in short
    stretches over the time the board was on screen. People move all the time; more stretches beat longer ones.
    """
    runs = sorted(runs, key=lambda r: -r.seconds)[:14]
    total = sum(r.seconds for r in runs) or 1.0
    gained = 0
    for r in runs:
        gained += _recover(video, r, layouts[r.layout], masker, store, job, max(4.0, budget * r.seconds / total), fps, keep)
    return gained


def _stretches(a: float, b: float, budget: float, piece: float = 5.0) -> list[tuple[float, float]]:
    span = b - a
    if span <= budget * 1.2:
        return [(a, b)]
    n = max(1, round(budget / piece))
    return [(a + span * (i + 0.5) / n - piece / 2, a + span * (i + 0.5) / n + piece / 2) for i in range(n)]


def _recover(video: Video, r: Run, lay: Layout, masker: Masker, store: ViewStore, job: Job, budget: float, fps: float, keep: int) -> int:
    im, seen = store.load(r.id)
    H, W = seen.shape
    box = lay.box((H, W))
    if box is None:
        return 0
    x0, y0, x1, y1 = box
    x0, y0 = x0 // 2 * 2, y0 // 2 * 2
    x1, y1 = x0 + (x1 - x0) // 2 * 2, y0 + (y1 - y0) // 2 * 2
    want = ~seen[y0:y1, x0:x1]
    if lay.overlay is not None:  # an opaque box never moves, so there is nothing to wait for
        want &= ~lay.overlay[y0:y1, x0:x1]
    if want.sum() < 200:
        return 0
    h, w = want.shape
    if r.seconds < 8:
        fps = 10.0
    idx = np.flatnonzero(want)  # only the covered pixels matter, and they are a small part of the crop
    buf = np.zeros((keep, len(idx), 3), np.uint8)
    cnt = np.zeros(len(idx), np.int32)
    for a, b in _stretches(r.t0 + 0.1, r.t1 - 0.1, budget):
        for yuv in window(video, a, b, fps, job, crop=(x0, y0, w, h)):
            f = bgr(yuv)
            ok = ~masker.crop(f, (x0, y0), (H, W), strict=True).ravel()[idx]
            if ok.any():
                at = np.flatnonzero(ok)
                buf[cnt[at] % keep, at] = f.reshape(-1, 3)[idx[at]]
                cnt[at] += 1
        if cnt.min() >= 5:  # everything has been seen
            break
    got = np.zeros((h, w), bool)
    got.ravel()[idx] = cnt >= 3
    if not got.any():
        return 0
    hide = np.arange(keep)[:, None] >= np.minimum(cnt, keep)[None]
    m1, l1, h1 = _stats(buf[:, None], hide[:, None])
    med, lo, hi = (np.full((h * w, 3), 255, np.uint8) for _ in range(3))
    for dst, src in ((med, m1), (lo, l1), (hi, h1)):
        dst[idx] = src[0]
    med, lo, hi = (x.reshape(h, w, 3) for x in (med, lo, hi))
    # pixels that never settle down are leftovers of the presenter, not board
    steady = top(hi.astype(np.int16) - lo) < 90
    use = cv2.morphologyEx((got & steady).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)) > 0
    im[y0:y1, x0:x1][use] = med[use]
    seen[y0:y1, x0:x1][use] = True
    store.save(r.id, im, seen)
    return int(use.sum())


def tidy(im: np.ndarray, seen: np.ndarray) -> np.ndarray:
    """Removes solid grey or dark leftovers (a sleeve, the edge of a chair) that touch the covered area. Text is too thin to match."""
    H, W = seen.shape
    hole = (~seen).astype(np.uint8)
    e = max(4, W // 160)
    hole[:e], hole[-e:], hole[:, :e], hole[:, -e:] = 0, 0, 0, 0
    if hole.sum() < 0.001 * H * W:
        return seen
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    if np.median(g[seen]) < 110:
        return seen
    sat = top(im).astype(np.int16) - low(im)
    k = max(5, W // 213) | 1
    core = cv2.morphologyEx(((g < 188) & (sat < 26) & seen).astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    _n, lab, st, _ = cv2.connectedComponentsWithStats(core)
    touch = cv2.dilate(hole, np.ones((7, 7), np.uint8)) > 0
    kill = np.zeros_like(core)
    for i in np.unique(lab[touch & (core > 0)]):
        if i and 60 < st[i][4] < 0.02 * H * W:
            kill[lab == i] = 1
    if not kill.any():
        return seen
    near = cv2.dilate(hole, np.ones((W // 43,) * 2, np.uint8)) > 0
    return seen & ~((cv2.dilate(kill, np.ones((15, 15), np.uint8)) > 0) & near)
