"""Finds writing that was wiped off again: worked examples, side notes, things a "final state" page would lose."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np

from .compose import Canvas
from .job import Job
from .media import Video, still
from .presenter import Masker
from .register import Board, ink
from .segment import Layout, Run, Samples
from .views import ViewStore


@dataclass
class Moment:
    board: int
    run: int
    t: float
    area: float  # share of the picture that is lost writing
    box: tuple[float, float, float, float]  # 0..1 of the picture


def _writing(lost: np.ndarray) -> tuple[float, tuple[float, float, float, float]] | None:
    """Keeps pen strokes; drops mouse cursors, menus and highlighter edges."""
    h, w = lost.shape
    m = lost.astype(np.uint8)
    solid = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((max(5, w // 60),) * 2, np.uint8))
    if solid.sum() > 0.3 * max(1, m.sum()):
        return None
    n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((max(3, w // 90),) * 2, np.uint8)))
    ok = [k for k in range(1, n) if st[k][4] > 0.00009 * h * w]
    if not ok:
        return None
    real = m[np.isin(lab, ok)].sum() / (h * w)
    x0, y0 = min(st[k][0] for k in ok), min(st[k][1] for k in ok)
    x1, y1 = max(st[k][0] + st[k][2] for k in ok), max(st[k][1] + st[k][3] for k in ok)
    if real < 0.0016 or (x1 - x0) < 0.06 * w or len(ok) < 3:
        return None
    return float(real), (x0 / w, y0 / h, x1 / w, y1 / h)


def _patches(g: np.ndarray, last: np.ndarray) -> np.ndarray:
    """Solid areas that differ: highlighter, a selection box, a menu or tool palette. Pen strokes are thin."""
    w = g.shape[1]
    d = (cv2.absdiff(g, last) > 12).astype(np.uint8)
    solid = cv2.morphologyEx(d, cv2.MORPH_OPEN, np.ones((w // 64 | 1,) * 2, np.uint8))
    return cv2.dilate(solid, np.ones((w // 60 | 1,) * 2, np.uint8)) > 0


def find(boards: list[Board], canvas: Callable[[int], Canvas], have: set[int], runs: list[Run], s: Samples, layouts: list[Layout], store: ViewStore, video: Video, masker: Masker | None, job: Job) -> list[Moment]:
    """Cheap hints first, then proof: a moment counts only if its writing is missing from the finished board and from
    every moment already accepted. That also keeps one page per note instead of ten pages of it growing."""
    W, H = video.size
    sh, sw = s.small.shape[1:]
    fw, fh = 960, round(960 * H / W)
    nine = np.ones((9, 9), np.uint8)

    def hint(r: Run) -> tuple[float, float] | None:
        """Something erased while the view stood still: (time, area)."""
        st = s.small[r.s : r.e + 1]
        # the closer look at the slide change may have seen the board after the last sample, just wiped
        last = cv2.imread(str(s.path(r.frames[-1])), cv2.IMREAD_GRAYSCALE) if r.frames and r.frames[-1] > r.e else None
        if last is not None:
            st = np.concatenate([st, cv2.resize(last, (sw, sh), interpolation=cv2.INTER_AREA)[None]])
        if len(st) < 3:
            return None
        free = cv2.dilate(layouts[r.layout].zone.astype(np.uint8), np.ones((max(3, sh // 16),) * 2, np.uint8)) == 0
        if len(st) > 240:
            st = np.concatenate([st[:-1 :len(st) // 240 + 1], st[-1:]])
        gap = max(1, round((r.e - r.s + 1) / len(st)))
        end = st[-1]
        kept = cv2.dilate((cv2.absdiff(end, cv2.GaussianBlur(end, (0, 0), 5)) > 12).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        now = np.stack([(cv2.absdiff(f, end) > 34) & (cv2.absdiff(f, cv2.GaussianBlur(f, (0, 0), 5)) > 13) & free & ~kept for f in st[:-1]])
        stay = now[:-1] & now[1:]
        c = stay.reshape(len(stay), -1).sum(1)
        i = int(c.argmax())
        area = float(c[i] / (sh * sw))
        i += int(now[i + 1].sum() >= now[i].sum())  # the fuller one of the two
        return (float(s.ts[min(r.e, r.s + i * gap)]), area) if area > 0.0008 else None

    def board(q: int) -> list[Moment]:
        b = boards[q]
        todo: list[tuple[float, int, float]] = []
        for k in b.views:
            h = hint(runs[k])
            if h:
                todo.append((h[1], k, h[0]))
        if len(b.views) > 1:
            todo += [(0.0, k, -1.0) for k in b.views if runs[k].steady]
        if not todo:
            return []
        c = canvas(q)
        # the finished board as ink, at the sharpness the views are compared in
        z = min(1.0, fw / W / (b.s.min() * c.z) if b.s.min() * c.z > 0 else 1.0)
        z = min(1.0, max(z, 0.25))
        size = (max(2, int(c.im.shape[1] * z)), max(2, int(c.im.shape[0] * z)))
        gray = cv2.cvtColor(cv2.resize(c.im, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        known = cv2.resize(c.seen.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST)
        shown = np.zeros(gray.shape, np.uint8)  # writing on accepted moments
        out: list[Moment] = []

        def judge(k: int, im: np.ndarray, seen: np.ndarray, t: float) -> tuple[Moment, np.ndarray, np.ndarray] | None:
            f, x, y = c.place(b, b.views.index(k))
            M = np.float32([[f * z * W / fw, 0, x * z], [0, f * z * H / fh, y * z]])
            flag = cv2.WARP_INVERSE_MAP | (cv2.INTER_AREA if f * z * W / fw > 1.5 else cv2.INTER_LINEAR)
            last = cv2.warpAffine(gray, M, (fw, fh), flags=flag, borderValue=255)
            sure = cv2.warpAffine(known, M, (fw, fh), flags=cv2.WARP_INVERSE_MAP | cv2.INTER_NEAREST)
            old = cv2.warpAffine(shown, M, (fw, fh), flags=cv2.WARP_INVERSE_MAP | cv2.INTER_NEAREST)
            g = cv2.cvtColor(cv2.resize(im, (fw, fh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            ok = cv2.erode(cv2.resize(seen.astype(np.uint8), (fw, fh), interpolation=cv2.INTER_NEAREST) & sure, nine)
            ok[:14], ok[-14:], ok[:, :14], ok[:, -14:] = 0, 0, 0, 0
            lost = (ink(g, 11, 34) > 0) & (cv2.dilate(ink(last, 11, 22), nine) == 0) & (ok > 0) & (cv2.absdiff(g, last) > 45) & (old == 0)
            lost &= ~_patches(g, last)
            hit = _writing(lost)
            return (Moment(q, k, t, *hit), lost, M) if hit else None

        for _, k, t in sorted(todo, key=lambda x: -x[0])[:60]:
            job.tick()
            r = runs[k]
            if t < 0:
                im, seen = store.load(k)
                t = max(r.t0, r.t1 - 0.3)
            else:
                got = still(video, t)
                if got is None:
                    continue
                im, seen = got, np.ones(got.shape[:2], bool)
                box = layouts[r.layout].box((H, W))
                if box:
                    seen[box[1] : box[3], box[0] : box[2]] = False if masker is None else ~masker(im, box)[box[1] : box[3], box[0] : box[2]]
            ov = layouts[r.layout].overlay
            if ov is not None:
                seen = seen & ~ov
            res = judge(k, im, seen, t)
            if res:
                m, lost, M = res
                out.append(m)
                shown |= cv2.warpAffine(cv2.dilate(lost.astype(np.uint8), nine), M, size, flags=cv2.INTER_NEAREST)
        return out

    found = job.map(board, sorted(have), workers=min(4, job.workers), label="boards")
    return sorted((m for ms in found for m in ms), key=lambda m: (m.board, m.t))
