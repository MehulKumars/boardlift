"""Splits a video into runs: stretches where the board stands still apart from writing and the presenter."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .job import Job
from .media import Video, bgr, sample, window

SMALL_W = 480
KEEP = 10  # full-size frames kept per run


@dataclass
class Run:
    id: int
    s: int
    e: int
    t0: float
    t1: float
    layout: int = -1
    frames: list[int] = field(default_factory=list)
    steady: bool = True  # False: caught in the middle of a scroll or an animation

    @property
    def n(self) -> int:
        return self.e - self.s + 1

    @property
    def seconds(self) -> float:
        return self.t1 - self.t0


@dataclass
class Layout:
    """A stretch of video in which the presenter stays in roughly the same area."""

    s: int
    e: int
    zone: np.ndarray  # bool, small size; True where the presenter (or another moving overlay) lives
    overlay: np.ndarray | None = None  # bool, full size; static parts drawn over the slides (webcam room, toolbar)
    cam: tuple[int, int, int, int] | None = None  # a webcam picture, in small-size pixels

    def box(self, shape: tuple[int, int], grow: float = 0.06) -> tuple[int, int, int, int] | None:
        """Zone as (x0, y0, x1, y1) in full-size pixels, grown a little."""
        ys, xs = np.where(self.zone)
        if len(xs) == 0:
            return None
        h, w = shape
        fx, fy = w / self.zone.shape[1], h / self.zone.shape[0]
        gx, gy = grow * w, grow * h
        return max(0, int(xs.min() * fx - gx)), max(0, int(ys.min() * fy - gy)), min(w, int((xs.max() + 1) * fx + gx)), min(h, int((ys.max() + 1) * fy + gy))


@dataclass
class Samples:
    ts: np.ndarray
    small: np.ndarray  # uint8 [n, h, w]
    dir: Path

    def path(self, i: int) -> Path:
        return self.dir / f"{i:06d}.jpg"

    def load(self, i: int) -> np.ndarray:
        im = cv2.imread(str(self.path(i)))
        if im is None:
            raise FileNotFoundError(self.path(i))
        return im


def ingest(video: Video, step: float, out: Path, job: Job) -> Samples:
    """One pass over the file: a small grey copy of every sampled frame in memory, the full frame on disk."""
    from concurrent.futures import ThreadPoolExecutor

    out.mkdir(parents=True, exist_ok=True)
    w, h = video.size
    sw, sh = SMALL_W, max(2, round(SMALL_W * h / w))
    ts: list[float] = []
    # one block that grows, because stacking a list at the end would need twice the memory
    small = np.empty((int(video.duration / step * 1.3) + 16, sh, sw), np.uint8)
    last: np.ndarray | None = None
    with ThreadPoolExecutor(max(2, job.workers // 2)) as pool:
        waiting = []
        for t, yuv in sample(video, step, job):
            i = len(ts)
            g = cv2.resize(yuv[:h], (sw, sh), interpolation=cv2.INTER_AREA)
            ts.append(t)
            if i == len(small):
                small = np.concatenate([small, np.empty((len(small) // 2 + 16, sh, sw), np.uint8)])
            small[i] = g
            # an unchanged picture needs no second copy on disk
            if last is None or (cv2.absdiff(g, last) > 14).mean() > 0.0004:
                waiting.append(pool.submit(_save, out / f"{i:06d}.jpg", yuv.copy()))
                last = g
            if len(waiting) > 48:
                waiting.pop(0).result()
            job.progress(t, video.duration, f"{clock(t)} of {clock(video.duration)}")
        for f in waiting:
            f.result()
    return Samples(np.array(ts), small[: len(ts)], out)


def _save(p: Path, yuv: np.ndarray) -> None:
    ok, b = cv2.imencode(".jpg", bgr(yuv), [cv2.IMWRITE_JPEG_QUALITY, 93])
    if not ok:
        raise OSError(f"could not encode {p.name}")
    p.write_bytes(b.tobytes())


def clock(t: float) -> str:
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def find_layouts(sm: np.ndarray, job: Job, span: int = 72) -> list[Layout]:
    """Where does the presenter sit? They move in most samples; writing touches a place once or twice."""
    n, h, w = sm.shape
    blank = np.zeros((h, w), bool)
    if n < 6:
        return [Layout(0, n - 1, blank)]
    span = min(span, max(6, n - 1))
    step = max(1, span // 2)
    parts: list[Layout] = []
    for a in range(0, max(1, n - span), step):
        job.tick()
        b = min(n, a + span + 1)
        parts.append(Layout(a, b - 1, _zone(sm[a:b])))
    # every sample belongs to the window centred closest to it; neighbours with the same zone are joined
    out: list[Layout] = []
    for k, p in enumerate(parts):
        s = 0 if k == 0 else (p.s + parts[k - 1].e) // 2 + 1
        e = n - 1 if k == len(parts) - 1 else (parts[k + 1].s + p.e) // 2
        if e < s:
            continue
        if out and _iou(out[-1].zone, p.zone) > 0.45:
            out[-1].zone = out[-1].zone | p.zone
            out[-1].e = e
        else:
            out.append(Layout(s, e, p.zone.copy()))
    # a calm stretch doesn't mean the presenter left; looking for them where they were costs little
    for i, p in enumerate(out):
        if not p.zone.any():
            near = [out[k].zone for k in (i - 1, i + 1) if 0 <= k < len(out)]
            p.zone = np.logical_or.reduce([p.zone, *near])
    return out


def _zone(sm: np.ndarray) -> np.ndarray:
    _, h, w = sm.shape
    if len(sm) < 6:
        return np.zeros((h, w), bool)
    d = cv2_absdiff(sm[:-1], sm[1:]) > 22
    share = d.reshape(len(d), -1).mean(1)
    calm = (share < 0.3) & (share > 0)  # ignore slide changes
    if calm.sum() < 5:
        return np.zeros((h, w), bool)
    return _solid(cv2.blur(d[calm].mean(0).astype(np.float32), (7, 7)), h, w)


Cam = tuple[int, int, tuple[int, int, int, int]]  # first sample, last sample, box


def find_cams(sm: np.ndarray, job: Job, span: int = 48) -> list[Cam]:
    """Webcam pictures: small rectangles in a corner that stay the same while the slides change, with something moving inside.

    Only candidates. Whether the thing that moves is a person has to be checked on full-size frames.
    """
    n = len(sm)
    out: list[Cam] = []
    for a in range(0, max(1, n - span // 2), span // 2):
        job.tick()
        st = sm[a : a + span]
        pick = [0]
        for i in range(1, len(st)):  # only moments that show something else prove anything
            if (cv2.absdiff(st[i], st[pick[-1]]) > 22).mean() > 0.04:
                pick.append(i)
        if len(pick) < 4:
            continue
        for box in _still_boxes(st[[pick[int(k)] for k in np.linspace(0, len(pick) - 1, min(16, len(pick)))]]):
            x0, y0, x1, y1 = box
            part = st[:, y0:y1, x0:x1].astype(np.int16)
            mid = np.median(part, 0)
            off = np.abs(part - mid)
            calm = np.median(off, 0) < 7  # the wall, not the person
            if not calm.mean() > 0.15 or (off > 22).mean() < 0.02:
                continue

            def there(i: int, r: tuple = (slice(y0, y1), slice(x0, x1)), m: np.ndarray = mid[calm], c: np.ndarray = calm) -> bool:
                return 0 <= i < n and bool((np.abs(sm[i][r][c] - m) < 24).mean() > 0.7)

            ok = [a + i for i in range(len(st)) if there(a + i)]
            if len(ok) < 6:
                continue
            s, e = ok[0], ok[-1]
            while there(s - 1) or there(s - 2):
                s -= 1 if there(s - 1) else 2
            while there(e + 1) or there(e + 2):
                e += 1 if there(e + 1) else 2
            twin = next((k for k, c in enumerate(out) if s <= c[1] and c[0] <= e), None)
            if twin is None:
                out.append((s, e, box))
            elif e - s > out[twin][1] - out[twin][0]:
                out[twin] = (s, e, box)
    return sorted(out)


def _still_boxes(st: np.ndarray) -> list[tuple[int, int, int, int]]:
    _, h, w = st.shape
    med = np.median(st, 0)
    spread = np.abs(st - med)
    same = (spread < 18).mean(0) >= 0.7
    paper = np.median(st[:, ::3, ::3])
    other = same & (np.abs(med - paper) > 14)
    bars = np.zeros((h, w), bool)  # a toolbar along the edge often touches the picture
    for rows in (range(h // 7), range(h - 1, h - h // 7, -1)):
        full = [r for r in rows if other[r].mean() > 0.7]
        for r in rows if full else ():
            bars[r] = True
            if r == full[-1]:
                break
    m = cv2.morphologyEx((other & ~bars).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((13, 13), np.uint8))
    m[bars] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    out = []
    for x, y, bw, bh, a in cv2.connectedComponentsWithStats(m)[2][1:]:
        corner = (x < 0.12 * w or x + bw > 0.88 * w) and (y < 0.16 * h or y + bh > 0.84 * h)
        if not corner or not 0.006 * w * h < bw * bh < 0.16 * w * h or not 0.4 < bw / bh < 2.8 or a < 0.5 * bw * bh:
            continue
        # a picture has four straight sides; a cut-out person leaves the slide visible around head and shoulders
        sides = [m[y + 2 : y + 5, x : x + bw], m[y + bh - 5 : y + bh - 2, x : x + bw], m[y : y + bh, x + 2 : x + 5], m[y : y + bh, x + bw - 5 : x + bw - 2]]
        if sum(q.size > 0 and q.mean() > 0.75 for q in sides) >= 3:
            out.append((max(0, int(x) - 2), max(0, int(y) - 2), min(w, int(x + bw) + 2), min(h, int(y + bh) + 2)))
    return out


def _box_iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    both = max(0, w) * max(0, h)
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both)


def with_cams(parts: list[Layout], cams: list[Cam], sm: np.ndarray) -> list[Layout]:
    """Gives every webcam picture its own stretch, and works out the neighbours without those samples."""
    if not cams:
        return parts
    n = len(sm)
    who = np.full(n, -1)
    for i, (s, e, _) in enumerate(cams):
        who[s : e + 1] = i
    lay = np.zeros(n, int)
    for i, p in enumerate(parts):
        lay[p.s : p.e + 1] = i
    cuts = [0, *(int(i) + 1 for i in np.where((np.diff(who) != 0) | ((np.diff(lay) != 0) & (who[:-1] < 0)))[0]), n]
    out: list[Layout] = []
    for a, b in itertools.pairwise(cuts):
        old = parts[lay[a]]
        if who[a] >= 0:
            x0, y0, x1, y1 = box = cams[who[a]][2]
            z = np.zeros(sm.shape[1:], bool)
            z[y0:y1, x0:x1] = True
            out.append(Layout(a, b - 1, z, cam=box))
        else:
            own = (a, b - 1) == (old.s, old.e) or b - a < 24
            out.append(Layout(a, b - 1, old.zone.copy() if own else _zone(sm[a:b])))
    return out


def cv2_absdiff(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return cv2.absdiff(a.reshape(len(a), -1), b.reshape(len(b), -1)).reshape(a.shape)


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    u = (a | b).sum()
    return 1.0 if u == 0 else float((a & b).sum() / u)


def _solid(act: np.ndarray, h: int, w: int) -> np.ndarray:
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(3, w // 20) | 1,) * 2)
    c = cv2.morphologyEx((act > 0.16).astype(np.uint8), cv2.MORPH_CLOSE, k)
    n, lab, st, _ = cv2.connectedComponentsWithStats(c)
    out = np.zeros((h, w), np.uint8)
    found: dict[int, float] = {}
    for i in range(1, n):
        x, y, bw, bh, a = st[i]
        lively = float(np.percentile(act[lab == i], 90))
        if a < 0.004 * h * w or lively < 0.28:
            continue
        # someone in front of the board comes in from below or from the side, a webcam picture sits in a corner,
        # and a floating camera bubble is compact and never still
        rim = x <= 2 or x + bw >= w - 2 or y + bh >= h - 2
        corner = (x < 0.08 * w or x + bw > 0.92 * w) and (y < 0.1 * h or y + bh > 0.9 * h)
        if rim or corner or (a > 0.55 * bw * bh and act[lab == i].mean() > 0.34):
            found[i] = lively
    for i, v in found.items():  # people never stop moving; a busy corner of the board does
        if v > 0.7 * max(found.values()):
            out[lab == i] = 1
    if out.any():  # where they lean over now and then, up to about a body's width away
        near = cv2.dilate(out, np.ones((max(3, h // 5), max(3, w // 3)), np.uint8)) > 0
        wide = cv2.morphologyEx((((act > 0.07) & near) | (out > 0)).astype(np.uint8), cv2.MORPH_CLOSE, k)
        n, lab = cv2.connectedComponents(wide)
        out = np.isin(lab, np.unique(lab[(out > 0) & (lab > 0)])).astype(np.uint8)
    ct, _ = cv2.findContours(out, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(out, ct, -1, 1, -1)
    return out.astype(bool)


def _moved(a: np.ndarray, b: np.ndarray, free: np.ndarray, gy: int = 9, gx: int = 16) -> bool:
    """True when the board itself changed between two small grey frames, not just the presenter or a pen stroke."""
    d = (cv2.absdiff(a, b) > 36) & free
    share = d.sum() / max(1, free.sum())
    if share < 0.003:
        return False
    if share > 0.02:
        return True
    hit = _cells(d, gy, gx) > 0.01
    content = (_cells((_edge(a) | _edge(b)) & free, gy, gx) > 0.004) | hit
    return bool(hit.sum() / max(4, content.sum()) > 0.45)


def refine(video: Video, runs: list[Run], s: Samples, layouts: list[Layout], job: Job) -> list[Run]:
    """Looks closely at every change of slide.

    Samples are seconds apart. Without this, anything written just before the teacher moves on is lost, and a slide
    shown between two samples is never seen at all.
    """
    _W, H = video.size
    sh, sw = s.small.shape[1:]
    grow = np.ones((max(3, sh // 22),) * 2, np.uint8)

    def look(k: int) -> tuple[int, list[tuple[float, float, int]]]:
        a, b = runs[k], runs[k + 1]
        t0, t1 = float(s.ts[a.e]), float(s.ts[b.s])
        free = cv2.dilate((layouts[a.layout].zone | layouts[b.layout].zone).astype(np.uint8), grow) == 0
        fps = min(4.0, 48 / max(0.2, t1 - t0))
        big = list(window(video, t0, t1 + 0.5 / fps, fps, job))
        if len(big) < 3:
            return k, []
        small = [cv2.resize(f[:H], (sw, sh), interpolation=cv2.INTER_AREA) for f in big]
        parts: list[list[int]] = [[0]]
        for i in range(1, len(small)):
            if _moved(small[i - 1], small[i], free) or _moved(small[parts[-1][0]], small[i], free):
                parts.append([i])
            else:
                parts[-1].append(i)
        out = []
        for i, p in enumerate(p for p in parts if p[0] == 0 or p[-1] == len(big) - 1 or len(p) / fps >= 0.7):
            # straight to disk: a long lecture has thousands of these pictures. Numbers this high mean "between samples"
            at = 1_000_000 + k * 64 + i
            if p[-1] < len(big) - 1:  # the state after the change is in the samples already
                _save(s.path(at), big[p[-1]])
            out.append((t0 + p[0] / fps, t0 + (p[-1] + 1) / fps, at))
        return k, out

    found = job.map(look, range(len(runs) - 1), workers=min(8, job.workers), label="slide changes")

    calm = [r.n >= 2 for r in runs]
    between: dict[int, list[Run]] = {}
    for k, parts in found:
        if not parts:
            continue
        a, b = runs[k], runs[k + 1]
        first, last = parts[0], parts[-1]
        if len(parts) == 1:  # a slow fade; nothing to gain
            calm[k] = calm[k + 1] = True
            continue
        a.t1, b.t0 = first[1], last[0]
        if first[1] - first[0] >= 0.5:
            calm[k] = True
            a.frames.append(first[2])  # the board as it was right before the change
        if last[1] - last[0] >= 0.5:
            calm[k + 1] = True
        mid = [p for p in parts[1:-1] if p[1] - p[0] >= 0.75]
        between[k] = [Run(-1, a.e, a.e, p[0], p[1], a.layout, [p[2]]) for p in mid]
    out: list[Run] = []
    for k, r in enumerate(runs):
        r.steady = calm[k]
        out.append(r)
        out.extend(between.get(k, []))
    for i, r in enumerate(out):
        r.id = i
    return out


def find_runs(s: Samples, layouts: list[Layout], step: float, job: Job) -> list[Run]:
    """Cuts wherever the board itself moves: next slide, scroll, zoom."""
    sm, n = s.small, len(s.ts)
    h, _w = sm.shape[1:]
    breaks: list[int] = []
    lay = np.zeros(n, int)
    for i, p in enumerate(layouts):
        lay[p.s : p.e + 1] = i
    free = [cv2.dilate(p.zone.astype(np.uint8), np.ones((max(3, h // 22),) * 2, np.uint8)) == 0 for p in layouts]
    for i in range(n - 1):
        if i % 64 == 0:
            job.progress(i, n)
        a, b = layouts[lay[i]], layouts[lay[i + 1]]
        if a.cam != b.cam or _moved(sm[i], sm[i + 1], free[lay[i]] & free[lay[i + 1]]):
            breaks.append(i)
    starts, ends = [0, *[b + 1 for b in breaks]], [*breaks, n - 1]
    end = float(s.ts[-1]) + step
    runs = [Run(k, a, b, float(s.ts[a]), float(s.ts[b + 1]) if b + 1 < n else end, int(lay[(a + b) // 2])) for k, (a, b) in enumerate(zip(starts, ends, strict=True))]
    for r in runs:
        _pick_frames(r, s)
    used = {i for r in runs for i in r.frames}
    for p in s.dir.glob("*.jpg"):
        if int(p.stem) not in used:
            p.unlink(missing_ok=True)
    return runs


def _pick_frames(r: Run, s: Samples) -> None:
    """Evenly spaced frames that exist on disk, always including the last state of the board."""
    have = [i for i in range(r.s, r.e + 1) if s.path(i).exists()]
    if not have:  # identical to the frame before the run started
        k = r.s
        while k > 0 and not s.path(k).exists():
            k -= 1
        have = [k]
    if len(have) > KEEP:
        have = [have[round(x)] for x in np.linspace(0, len(have) - 1, KEEP)]
    r.frames = sorted(set(have))


def _edge(g: np.ndarray) -> np.ndarray:
    return cv2.absdiff(g, cv2.blur(g, (5, 5))) > 10


def _cells(m: np.ndarray, gy: int, gx: int) -> np.ndarray:
    return cv2.resize(m.astype(np.float32), (gx, gy), interpolation=cv2.INTER_AREA)
